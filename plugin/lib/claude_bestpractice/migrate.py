"""What an upgrade owes a repository that already has state in it.

A plugin that keeps growing keeps changing the shape of what it wrote last month. Three
things follow, and only the first is usually handled.

**Old state must keep loading.** A field added today is absent in every record written
before it, and "absent" has to read as a default rather than as a parse failure. That is
cheap and it is done at the readers.

**Broken state must be repaired, not stepped around.** A truncated file, a record from a
version with a bug in its writer, a task file that lost its frontmatter — these survive
upgrades indefinitely, because nothing goes looking for them. They are found here.

**A workaround the plugin caused must be taken over when the plugin grows the feature.**
This is the one nobody does. Before the ledger could park a task, the honest thing for a
session to do was write `docs/scoring/TODO-dictionary-realign.md` — and once parking
exists, that file is a second task system in a repository that now has a first one. Two
systems is worse than either, because neither is trusted and both are half-read.

Every step is idempotent and recorded, so an upgrade that runs twice does nothing the
second time, and a step added later runs once on a repository that has been installed for
months. Repairs run themselves. **Adoption does not** — it rewrites files in the
founder's repository, and a plugin that edits `docs/` on its own initiative during an
upgrade is a plugin nobody installs twice. It is detected, surfaced, and applied by one
command.
"""

from __future__ import annotations

import calendar
import contextlib
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path, PurePosixPath

from . import hostos, store
from .gitctx import GitContext, quiet_env

# Tier B, not Tier A, and decision 0001 is why: this is bookkeeping about what has been
# done to THIS clone, not a fact about the repository worth committing. Written to the
# working tree it dirtied `git status` on every session start — which an existing test
# caught, because a previous version of this plugin did exactly that with the stage marker.
#
# Per-clone means a fresh clone runs the repairs again, and that is correct rather than
# wasteful: every repair checks before it writes, so on already-repaired state they are
# no-ops, and a clone that genuinely needs them gets them.
LEDGER = "migrations.json"

# `TODO-<something>.md` is a task somebody parked by hand. A bare `TODO.md` is usually a
# curated document a project maintains on purpose, and adopting one would be taking over
# something that was never a workaround. The hyphen is the whole distinction, and it is
# the difference between helping and helping yourself to someone's documentation.
#
# The pattern used to accept an underscore as well, against the sentence above, and
# `third_party/libfoo/TODO_LIST.md` — somebody else's list — was rewritten to a pointer.
#
# In capitals, as a session writes it. Read in any case, `docs/todo-app-architecture.md` and
# `examples/todo-list.md` were parked tasks: the first session start in a repository that had
# never run this plugin rewrote both to pointers.
_PARKED_BY_HAND = re.compile(r"(?:^|/)TODO-[\w.-]+\.md$")

# Where the whole of an adopted note is kept when git never held it, under Tier A in the tree
# the note stood in.
ADOPTED = "adopted"

# The sentence left where an adopted file stood. Adoption has to recognise its own work:
# without this, a second run adopts the pointer, files a task whose body is the pointer
# text, and leaves a fresh pointer to adopt on the third — one task per invocation,
# forever. Found by running it twice.
POINTER = "Moved into the work ledger as task"

# Directories nobody parks a task in, and which are expensive to walk.
_SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".claude"}


def _done(ctx: GitContext) -> dict:
    record = store.read_json(store.tier_b(ctx, LEDGER), default={})
    return record if isinstance(record, dict) else {}


def _mark(ctx: GitContext, step: str, revision: int, detail: str) -> None:
    """Record a repair as done. A ledger that cannot be written leaves it to run again.

    Every step is idempotent, so the cost of an unrecorded one is a re-run that finds
    nothing to do. The cost of raising here was every repair after the first, on every
    session start for as long as the ledger stayed unwritable — and, before `repair` took
    its lock, the session start itself: this sat outside the guard around each step.
    """
    record = _done(ctx)
    record[step] = {
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "revision": revision,
        "detail": detail,
    }
    try:
        store.write_json(store.tier_b(ctx, LEDGER), record)
    except OSError:
        return


def _ran_at(ctx: GitContext, step: str) -> int:
    """Which revision of this repair the clone has had, or -1 for none at all.

    A record written before repairs carried revisions reads as 0, so every repair at
    revision 1 or above runs again on it. That is the point rather than a side effect:
    such a clone was last reconciled by code that has since changed. A revision that is
    not a number reads the same way — it raised, before any step was guarded, and a
    session start with it in the ledger produced no board at all.
    """
    entry = _done(ctx).get(step)
    if entry is None:
        return -1
    try:
        return int(entry.get("revision") or 0) if isinstance(entry, dict) else 0
    except (TypeError, ValueError, OverflowError):
        return 0


class Unfinished(Exception):
    """A repair that could not do all of its work, and must not be recorded as done.

    Raised by a step whose git call was refused: `repair` marks every step that returns,
    so a step that swallowed the refusal was recorded as done and never ran again. Its
    message is what did get done, reported the way a finished step's detail is.
    """


def pending(ctx: GitContext) -> list[str]:
    return [name for name, (revision, _) in _REPAIRS.items() if _ran_at(ctx, name) < revision]


# Held around a whole run, beside the ledger it guards. Sessions start together — restarting
# them after an upgrade is exactly that — and each ran every pending repair at once: in five
# trials out of five, four simultaneous starts filed one scratch TODO as two to four cards.
REPAIR_LOCK = "migrations.lock"
_LOCK_TIMEOUT = store.LOCK_ACQUIRE_TIMEOUT


def repair(ctx: GitContext) -> list[str]:
    """Reconcile this repository with what the installed version now knows. Returns what
    actually changed.

    Keyed by REVISION and not by name, which is the difference between an upgrade and a
    checklist. A repair whose implementation gets better — a case it missed, a shape it
    could not read, a file it should not have touched — has already been recorded as done
    in every repository that ran the old one, and under a name-keyed ledger those are
    exactly the repositories that never get the improvement. The founder upgrades on top
    of what was working, several versions at a time, so "already ran once" is the wrong
    question; "ran under which code" is the right one.

    Bump the revision beside a repair whenever what it does changes. Every step is still
    idempotent, so re-running one that has nothing left to fix costs a walk and writes
    nothing.

    Never raises. An upgrade that dies halfway through fixing something has left the
    repository worse than the defect it came to fix, and the founder with no way to tell
    which half ran.

    One run per clone at a time, with the ledger read again inside the lock, so a repair a
    sibling has just finished reads as finished. A session that cannot have the lock in time
    starts without the repairs and leaves them to the one holding it: waiting its whole
    start out, or running them beside it, is the defect.
    """
    if not pending(ctx):
        return []
    try:
        with store.file_lock(store.tier_b(ctx, REPAIR_LOCK), timeout=_LOCK_TIMEOUT):
            return _repair_pending(ctx)
    except (store.LockTimeout, OSError):
        return []


def _repair_pending(ctx: GitContext) -> list[str]:
    """Every repair this clone has not had at its current revision. Callers hold the lock.

    None while git cannot list the clone's trees: many repairs walk every tree, some through
    readers that then fall back to the trees known without git, and one that saw only those
    was recorded done for good (decision 0105). They wait for the next start.
    """
    from . import gitpolicy
    from .gitctx import GitError

    try:
        gitpolicy.working_trees(ctx)
    except GitError:
        return []
    changed: list[str] = []
    for name, (revision, step) in _REPAIRS.items():
        if _ran_at(ctx, name) >= revision:
            continue
        try:
            detail = step(ctx)
        except Unfinished as partly:
            changed.extend([f"{name}: {partly}"] if str(partly) else [])
            continue
        except Exception:  # noqa: BLE001 - a failed repair must not brick a session
            continue
        _mark(ctx, name, revision, detail)
        if detail:
            changed.append(f"{name}: {detail}")
    return changed


def repaired_line(changed: list[str]) -> str:
    """What the upgrade actually changed in this repository, said once.

    Empty on every session that found nothing to fix, which is all of them after the
    first — a repair that writes to the founder's tree and says nothing is indistinguishable
    from a session that decided to edit their files on a whim.
    """
    if not changed:
        return ""
    shown = "; ".join(changed[:3])
    more = f" (+{len(changed) - 3} more)" if len(changed) > 3 else ""
    return f"\nupgrade repaired this repository: {shown}{more}"


def _backfill_task_paths(ctx: GitContext) -> str:
    """Task files written before tasks carried the files they were about.

    Readers already default the field to empty, so nothing is broken — but a task with no
    `paths:` line cannot be told apart from one where the field was deliberately left
    empty, and the parking gate refuses the second. Writing the empty field makes the
    distinction real.
    """
    from . import plan

    touched = 0
    for task in plan.load_all(ctx):
        try:
            text = task.path.read_text(encoding="utf-8")
        except OSError:
            continue
        if not text.startswith("---") or "\npaths:" in text:
            continue
        head, sep, rest = text.partition("\n---")
        if not sep:
            continue
        store.atomic_write(task.path, f"{head}\npaths: {sep}{rest}", mode=0o644)
        touched += 1
    return f"{touched} task file(s) given a paths field" if touched else ""


def _quarantine_unreadable_state(ctx: GitContext) -> str:
    """Committed state that no longer parses, moved aside instead of read past forever.

    A half-written JSON file under Tier A survives every upgrade: each reader catches its
    own decode error and carries on with a default, so nothing is broken loudly and
    nothing is ever fixed. Moved to `.broken` with the original kept, because deleting a
    founder's file to fix a parse error is not a trade this plugin gets to make.

    Never `config.json`. It is not this plugin's state but the founder's word, committed and
    edited by hand, and setting it aside showed their config as deleted in `git status`
    while every gate went on at the defaults. A broken one is named on the board instead.
    """
    from . import config

    root = store.tier_a(ctx)
    moved = 0
    for path in sorted(root.glob("*.json")):
        raw = store.read_json(path, default=None)
        if raw is not None or path.name == config.CONFIG_NAME:
            continue
        try:
            hostos.replace(path, path.with_suffix(".json.broken"))
        except OSError:
            continue
        moved += 1
    return f"{moved} unreadable state file(s) set aside as .broken" if moved else ""


def _absorb_scratch_todos(ctx: GitContext) -> str:
    """Pull the scratch TODO files the plugin's own absence caused into the ledger.

    An upgrade has to fix the repository it lands in, not only behave better on the next
    one. A founder updates the plugin on top of what was working, so a workaround written
    before the ledger could park a task stays a second source of truth forever unless the
    upgrade absorbs it — and the sessions that read one never see the other.

    Only the mechanical half. `parked_by_hand` finds files a SESSION wrote as a stand-in,
    and importing one needs no judgement: the original is rewritten to a pointer, so
    nothing that linked to it breaks, and `adopt` keeps the whole text where git does not. Prose registries the
    founder curates are still only reported, because deciding what in them is a task is
    the agent's job and not a regex's.
    """
    adopted = []
    for path in parked_by_hand(ctx):
        try:
            task_id = adopt(ctx, path)
        except OSError:
            continue
        adopted.append(f"{path.relative_to(ctx.worktree_root).as_posix()} -> {task_id}")
    return "; ".join(adopted)



def _our_trees(records: list) -> dict:
    """The trees this plugin provisioned, keyed by where they are now."""
    found = {}
    for record in records:
        body = store.read_json(record, default={}) or {}
        current = Path(str(body.get("path") or ""))
        if body.get("provisioned_by_plugin") and hostos.is_dir(current):
            found[hostos.resolve(current)] = (record, body)
    return found


def _repoint(ours: dict, was: Path, now: Path) -> None:
    """Follow a moved tree in our registry, or the next refusal names a path that is gone.

    Silent for a tree we never recorded — the founder's own, which is now moved too and
    has nothing here to update.
    """
    record, body = ours.get(hostos.resolve(was), (None, None))
    if record is None:
        return
    body["path"] = str(now)
    store.write_json(record, body)


def _trees_that_still_prompt(ctx: GitContext, home: Path) -> list[Path]:
    """Every worktree entering still asks about, ours and the founder's alike.

    Going by our own records alone was the whole defect: a tree the founder made by hand,
    or one the CLI's `--worktree` flag made, has no record here — so the repair could not
    see it and never would, and entering it asked for authorisation on every session,
    forever. Reported three times before the cause was looked for in this function rather
    than in the CLI's changelog.

    Git is the register that knows about all of them.

    Skipped: a tree already under `home` is where it should be; the tree THIS session is
    standing in cannot be moved out from under itself; and a tree a live session records
    as its own belongs to work in progress — moving a directory out from under a running
    session breaks it.

    The main checkout is skipped too, and that line is belt over braces rather than a
    rule: `git worktree move` refuses the main working tree on its own, so no test can
    tell the check from its absence. Said plainly rather than dressed up, and kept because
    it saves a pointless subprocess — the same honest claim the sibling guard below makes.
    """
    from .gitctx import worktree_paths

    # Not caught. A repair that raises is left for the next start (`_repair_pending`), and one
    # that found no trees because git could not list them was recorded done (decision 0105).
    registered = worktree_paths(ctx)
    keep = _trees_to_leave_alone(ctx)
    if keep is None:
        return []
    return [p for p in registered if p not in keep and _still_prompts(p, home)]


def _trees_to_leave_alone(ctx: GitContext) -> set[Path] | None:
    """Paths moving would break: the main checkout, this session's tree, and any tree a
    live session records as its own.

    `None` when the live sessions cannot be read — which is not the same as "none are
    live" and must not collapse into it. Unknown means move nothing: the alternative is
    relocating a directory out from under a session that is working in it, and a repair
    that does that is worse than the prompt it came to remove.
    """
    from . import sessions, worktree

    keep = {hostos.resolve(worktree.main_checkout(ctx)), hostos.resolve(ctx.worktree_root)}
    try:
        return keep | {hostos.resolve(Path(rec.worktree)) for rec in sessions.live_sessions(ctx)}
    except Exception:  # noqa: BLE001 - a repair must never be what breaks a session start
        return None


def _still_prompts(path: Path, home: Path) -> bool:
    """A directory that exists and is not already in the no-prompt zone."""
    try:
        return hostos.is_dir(path) and hostos.resolve(home) not in path.parents
    except OSError:
        return False


def _move_trees_into_the_no_prompt_zone(ctx: GitContext) -> str:
    """Trees this plugin made beside the repository, moved to where entering never asks.

    `EnterWorktree` prompts for approval on any path outside `.claude/worktrees/`,
    unconditionally, before permissions are consulted — so every tree provisioned before
    v1.14.0 asks the founder for authorisation on every entry, forever. Changing where new
    ones are made left the existing eight exactly as they were.

    `git worktree move` and not a delete-and-recreate: it carries the branch and the
    uncommitted work with it, verified against a dirty tree. Without `--force`, so a locked
    tree or one with submodules is left alone rather than broken.

    Revision 3: in a clone whose main entry is a bare repository the home moved from inside
    the git directory to beside it (`worktree.home_of`), and the trees already made in there
    follow it the same way.
    """
    from . import worktree

    home = worktree.home_of(ctx)
    moved = []
    try:
        records = sorted(store.tier_b(ctx, "worktrees").glob("*.json"))
    except OSError:
        return ""
    by_path = _our_trees(records)
    theirs = [p for p in _trees_that_still_prompt(ctx, home) if hostos.resolve(p) not in by_path]

    for current in [p for p in _trees_that_still_prompt(ctx, home) if hostos.resolve(p) in by_path]:
        # One guard, covering both cases: a tree already under the home resolves to itself,
        # and a sibling whose name is taken is left where it is rather than colliding.
        # Belt over braces, and said so rather than dressed up as a rule — `git worktree
        # move` refuses a self-move on its own, so no test can tell this line from its
        # absence. It saves a pointless subprocess, which is the honest claim for it. The
        # safety here is git's refusal, exactly as in the reaper.
        target = home / current.name
        if hostos.exists(target):
            continue
        worktree.hide(ctx)
        home.mkdir(parents=True, exist_ok=True)
        done = subprocess.run(
            ["git", "worktree", "move", str(current), str(target)],
            cwd=str(ctx.worktree_root), capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=120,
        )
        if done.returncode != 0:
            continue
        _repoint(by_path, current, target)
        moved.append(target.name)
    return _worktree_repair_note(moved, theirs)


def _worktree_repair_note(moved: list, theirs: list) -> str:
    """What the repair did, and what it deliberately only named.

    Named and not moved: going by our own records alone is what hid these for three
    reports — but a tree this plugin did not make may have an editor or a shell sitting in
    it, and `git worktree move` under a running process breaks it. Our own trees are
    different: the registry says who is in them.
    """
    said = []
    if moved:
        said.append(f"{len(moved)} worktree(s) moved under .claude/worktrees/, where "
                    "entering them no longer asks for approval")
    if theirs:
        shown = ", ".join(str(p) for p in theirs[:3])
        more = f" (+{len(theirs) - 3} more)" if len(theirs) > 3 else ""
        said.append(
            f"{len(theirs)} worktree(s) this plugin did not make sit outside "
            f".claude/worktrees/, so entering them asks for approval every time: {shown}"
            f"{more}. `EnterWorktree` into one has the gate move it there first, or `git "
            "worktree move <path> <repo>/.claude/worktrees/<name>` moves it"
        )
    return "; ".join(said)


def _lift_the_tool_call_ceiling(ctx: GitContext) -> str:
    """The ceiling this plugin invented, taken back out of repositories that kept it.

    `max_tool_calls` defaulted to 2000 and `config.save` writes every key, so the number is
    on disk in every repository that ever saved a config — and a fix that only changes the
    default leaves all of them blocked. The founder upgrades on top of what was working.

    Only the value this plugin chose. A number the founder set themselves is their word on
    the subject and is left exactly as it is.

    The copy every tree reads, which is the main checkout's (`config.founders_tree`).
    Revision 1 repaired whichever tree happened to start first, and once every tree read the
    main checkout's copy, a 2000 left there would have come back into force everywhere.
    """
    from . import config

    path = config.config_path(ctx)
    raw = store.read_json(path, default=None)
    if not isinstance(raw, dict) or raw.get("max_tool_calls") != 2000:
        return ""
    raw["max_tool_calls"] = 0
    store.write_json(path, raw, mode=0o644)
    return "the 2000-call ceiling this plugin set is off; set it yourself to bring it back"


def _drop_the_witness_timeout(ctx: GitContext) -> str:
    """The second ceiling this plugin invented, taken back out the same way.

    v1.37.0 made the witness timeout configurable, which read as a fix and was not: the
    300 seconds it lifted sat inside a 900-second Stop hook budget, so a repository that
    raised it only moved the death of its run from our timeout to the harness's, where
    there is no message at all. The setting could not deliver what it promised.

    `config.save` writes every key, so the number is on disk in every repository that
    saved a config while it existed — and leaving it there leaves a knob that does
    nothing, which is worse than no knob. The ceiling comes from the hook budget now.
    In the main checkout's copy, for the reason the step above gives.
    """
    from . import config

    path = config.config_path(ctx)
    raw = store.read_json(path, default=None)
    # The key check is belt over braces and said so rather than dressed up as a rule:
    # `repair` swallows what a step raises, so without it a config lacking the key would
    # fail on `pop` and change nothing either way. No mutation can tell this line from its
    # absence, which is why the test asserting it was deleted rather than kept.
    if not isinstance(raw, dict) or "witness_timeout_seconds" not in raw:
        return ""
    raw.pop("witness_timeout_seconds")
    store.write_json(path, raw, mode=0o644)
    return ("`witness_timeout_seconds` is gone — it could not grant time the Stop hook "
            "does not have; the ceiling now comes from the hook's own budget")


def _forget_a_statement_that_was_only_a_switch(ctx: GitContext) -> str:
    """The founder's word, taken by the wrong reader and kept as what the session is for.

    A line like `worktree_setup ['bash', 'infra/scripts/worktree_db_init.sh']` is a key
    and a value. Until this release it also cleared every test for a statement of work —
    it is long, and it names a path — so it became the session's task, and stayed there:
    on the board, in the branch name, and quoted back by every scope-drift refusal (#166).

    The fix stops it happening. This takes it out of the sessions it already happened to,
    because the founder upgrades on top of what was working and a statement is only
    replaced when they say something new.
    """
    from . import config, sessions

    cleared = 0
    for rec in sessions.load_all(ctx):
        if rec.task_statement and config.is_only_a_switch(rec.task_statement):
            sessions.touch(ctx, rec.session_id, task_statement="")
            cleared += 1
    if not cleared:
        return ""
    return (f"{cleared} session(s) had a config line as their task statement; cleared, and "
            "the next thing the founder says will fill it")


def _collapse_the_decision_inbox(ctx: GitContext) -> str:
    """One row per draft, in a store that had fifteen copies of some of them.

    `record` appended unconditionally while the extractor re-read the same recent turns
    every time it ran, so the inbox reached sixty rows carrying four distinct sentences —
    and `claude-bp status` pointed at it as the next action. Nobody reviews a list that
    deep, and a list nobody can act on drifts without limit.

    Revision 2: a re-sighting still appended a row, and one clone's inbox had grown back to
    10.9 MB by the time its machine was audited. `record` now collapses it past a size.
    """
    from . import drafts

    dropped, waiting = drafts.collapse(ctx)
    if not dropped:
        return ""
    return (f"{dropped} duplicate decision draft(s) collapsed; the inbox now holds "
            f"{waiting} waiting to be reviewed")


def _drop_defects_from_things_that_are_not_gates(ctx: GitContext) -> str:
    """Crashes captured from programs this plugin does not ship.

    `guard` is reached by importing the library, so anything that imports it and raises
    was recorded — ninety-four rows of this plugin's own test fixture, `RuntimeError:
    kaboom`, sitting behind a command whose whole job is to file them at GitHub.
    """
    from . import defects

    path = store.tier_b(ctx, defects.DEFECTS_FILE)
    rows = [row for row in store.read_jsonl(path) if isinstance(row, dict)]
    if not rows:
        return ""
    try:
        ours = {entry.name for entry in (Path(__file__).resolve().parents[2] / "bin").iterdir()}
    except OSError:
        return ""
    keep = [row for row in rows if str(row.get("gate", "")) in ours]
    if len(keep) == len(rows):
        return ""
    dropped = len(rows) - len(keep)
    store.rewrite_jsonl(path, keep)
    return (f"{dropped} captured crash(es) came from something this plugin does not ship; "
            "dropped, because `claude-bp-report send` would have filed them")


def _carry_this_worktrees_tasks_home(ctx: GitContext) -> str:
    """Task files stranded in a worktree, moved to the main checkout where they survive.

    Until #200 a task added in a worktree was written into that worktree and nowhere
    else, so `git worktree remove` destroyed it — and where `.claude/claude-bestpractice/`
    is covered by an ignore rule, which the health line already reports, git never held a
    copy either. New tasks land in the main checkout now; these are the ones already
    sitting in a tree that is going to be removed.

    THIS worktree's only, never a sibling's. A session owns the tree it stands in and
    nothing else. That was to have each tree carry its own at its next session start, and
    did not: the record of a repair is the clone's, so this ran in the first tree to start
    and no other. Repair 0051 carries the rest, under the claim lock (decision 0106).

    A name already present in the main checkout is left alone rather than overwritten:
    the reader ranks copies by how far the lifecycle has carried them, and clobbering a
    `done/` copy with a stale `next/` one is exactly the reversal #123 fixed.
    """
    from . import plan, worktree

    try:
        home = hostos.resolve(worktree.main_checkout(ctx))
    except Exception:  # noqa: BLE001 - an unlistable clone has nowhere to carry them to
        return ""
    # Which is also how "run from the main checkout" ends: `main_checkout` returns the
    # tree we are standing in, and there is nothing to carry anywhere. An `is_worktree`
    # test above this said the same thing twice, and no mutation could tell them apart.
    if home == hostos.resolve(ctx.worktree_root):
        return ""

    ours = ctx.worktree_root / store.TIER_A_DIRNAME / plan.PLAN_DIR
    theirs = home / store.TIER_A_DIRNAME / plan.PLAN_DIR
    carried = sum(
        _carry_one(path, theirs / state / path.name)
        for state in plan.STATES
        for path in sorted((ours / state).glob("[0-9][0-9][0-9][0-9]-*.md"))
        if not _already_home(theirs, path.name, plan.STATES)
    )
    return f"{carried} task(s) moved out of this worktree, where removal would erase them" \
        if carried else ""


def _already_home(home: Path, name: str, states: tuple) -> bool:
    """Is this task file in the main checkout already, in ANY state?

    Any state, because the copy there may have moved on: the reader ranks copies by how
    far the lifecycle carried them, so carrying a stale `next` over a `done` is the
    reversal #123 fixed, re-entered through the repair.
    """
    return any(hostos.exists(home / state / name) for state in states)


def _carry_one(path: Path, target: Path) -> int:
    """Move one task file, or leave it where it is. Returns how many moved, for the sum.

    The move reaches the index when git was tracking the file. Without that this repair
    RECREATED the defect the one after it exists to undo: a tracked file leaving a worktree
    with git never told is a bare `D` in that tree (#208). It is a staged deletion there now,
    and nothing is added where it lands: the ledger is out of git (decision 0018).
    """
    from . import plan

    try:
        store.ensure_dir(target.parent)
        hostos.replace(path, target)
    except OSError:
        return 0
    plan.follow_across_trees(path)
    return 1


# name -> (revision, step). Raise the revision when the step's behaviour changes; every
# clone that ran an older revision reconciles again on its next session start.
def _shrink_unverified_reasons(ctx: GitContext) -> str:
    """Failure markers written when a gate's reason had no length limit.

    `unverified.jsonl` is append-only and clone-wide, and every pull-request readiness
    check parses the whole of it. Until 1.54.0 the row carried the gate's reason verbatim,
    and the reason carried the end of the suite output — bounded at 25 LINES and nothing
    else. One run that failed with a base64 blob, a wide assert diff or a minified bundle
    on a single line wrote that line here, permanently, to be re-parsed on every check
    afterwards.

    Only the field shrinks. Which branch finished unverified is the only thing any reader
    looks at, and dropping the row would forgive a finish nobody proved.
    """
    path = store.tier_b(ctx, "unverified.jsonl")
    rows = store.read_jsonl(path)
    if not rows:
        return ""
    cap = 2000
    shrunk = 0
    out = []
    for row in rows:
        if isinstance(row, dict) and len(str(row.get("reason") or "")) > cap:
            row = {**row, "reason": str(row["reason"])[:cap]}
            shrunk += 1
        out.append(row)
    if not shrunk:
        return ""
    store.rewrite_jsonl(path, out)
    return f"{shrunk} oversized unverified-finish record(s) trimmed"


def _close_cards_whose_work_shipped(ctx: GitContext) -> str:
    """Cards left in flight by a ledger that had no closing half.

    Until 1.56.0 nothing anywhere closed a card: `plan.complete` had one caller, the CLI,
    so a card reached `doing` because a gate demanded it and left only if somebody
    remembered to type the command. Every repository that has been running this plugin
    therefore carries rows saying work is in flight over work that shipped weeks ago —
    this one carried card 0050 for four days, over a release it had merged and tagged on
    the first of them. The new rule closes them going forward and reaches nothing already
    on the board, which is the half an upgrade owes.

    Two conditions, both conservative, because this runs unattended in somebody's
    repository. The owner must not be a live session — a card a chat is holding right now
    is that chat's to close. And EVERY file the card named must have reached the trunk from
    the card's own branch, where `settle_delivered` needs only one: it is judging a delivery
    it watched happen, and this is inferring one from the state left behind.
    """
    from . import plan, sessions
    from .gitctx import trunk as the_trunk

    trunk = the_trunk(ctx).remote
    closed = 0
    for task in plan.load_all(ctx, plan.DOING):
        holder = sessions.get(ctx, task.owner) if task.owner else None
        if holder is not None and sessions.is_live(ctx, holder):
            continue
        if not trunk or not _delivered_by_its_branch(ctx, task, trunk):
            continue
        closed += len(plan.settle_delivered(ctx, task.owner, task.paths, "the trunk"))
    return f"{closed} in-flight card(s) closed over work already on the trunk" if closed else ""


def _delivered_by_its_branch(ctx: GitContext, task, trunk: str) -> bool:
    """Did the branch this card was claimed on put every file it names on the trunk?

    Asked of that BRANCH, never of whichever tree happens to run the repair. A tree that
    never touched the files holds the trunk's content by definition — the main checkout
    beside a sibling worktree whose work is unmerged, which is the default workflow — and
    this closed such a card as shipped, delivery note and all, while its work sat in the
    sibling with `git branch --no-merged` still listing it.

    Content, not ancestry, so a squash merge counts. And the branch must have touched those
    files since the card was filed: one still standing where it was cut holds the trunk's
    content too, and that equality is about work nobody did.
    """
    from .gitctx import _run

    tip = _run(["rev-parse", "--verify", "--quiet", f"refs/heads/{task.branch}"],
               ctx.worktree_root, check=False) if task.branch else ""
    if not tip or not task.paths:
        return False
    touched = _run(["log", "-1", "--format=%ct", tip, "--", *task.paths],
                   ctx.worktree_root, check=False)
    if not touched.isdigit() or int(touched) < _filed_at(task.created_at):
        return False
    return all(_blob_at(ctx, tip, rel) == _blob_at(ctx, trunk, rel) != "" for rel in task.paths)


def _blob_at(ctx: GitContext, rev: str, rel: str) -> str:
    from .gitctx import _run

    return _run(["rev-parse", "--verify", "--quiet", f"{rev}:{rel}"], ctx.worktree_root,
                check=False)


def _filed_at(created_at: str) -> float:
    """When a card was filed; never, when it does not say — nothing is closed on a guess."""
    try:
        return float(calendar.timegm(time.strptime(created_at, "%Y-%m-%dT%H:%M:%SZ")))
    except (TypeError, ValueError):
        return float("inf")


def _ledger_root(ctx: GitContext) -> Path:
    """The checkout the ledger lives in, whichever tree is asking.

    The same answer `plan.plan_dir` gives, and for the same reason: the main checkout is
    the one tree in a clone that outlives every other.
    """
    from . import worktree

    try:
        return worktree.main_checkout(ctx)
    except Exception:  # noqa: BLE001 - an unlistable clone still has a tree to repair
        return ctx.worktree_root


def _restage_ledger_moves_git_lost(ctx: GitContext) -> str:
    """Renames earlier versions made on disk only, which git still reads as deletions.

    Until 1.61.1 a state transition unlinked the tracked file and wrote an untracked one.
    Where an ignore rule covers the ledger — the founder's global one does — the new file
    is invisible to `git status` and the old one shows as an unstaged `D`, so a paused task
    is indistinguishable from a deleted one. Fifty-odd of them had piled up in one checkout
    before anyone looked (#208).

    Matched by FILENAME, which carries the id and the slug and is what a transition keeps
    identical; a deletion whose file is nowhere on the board is left exactly as it is,
    because it may be a real one somebody meant.

    It restaged them as renames until the ledger left git (decision 0018). `follow_in_git`
    now stages the deletion and adds nothing, so a stranded `D` becomes the staged one the
    repair after this leaves everywhere else.

    Only from the main checkout itself. Run from a worktree it staged into the main
    checkout's index, which is not that tree's to write (#254) — and a session that starts
    in the main checkout takes every tracked card out of it anyway, these included
    (`keep_the_ledger_out`).
    """
    from . import plan

    root = _ledger_root(ctx)
    if hostos.resolve(root) != hostos.resolve(ctx.worktree_root):
        return ""
    base = root.joinpath(store.TIER_A_DIRNAME, plan.PLAN_DIR)
    gone_paths = plan.stranded_deletions(root, base)
    if not gone_paths:
        return ""
    on_the_board = {
        path.name: path
        for state in plan.STATES
        for path in sorted((base / state).glob("*.md"))
    }
    moved = [
        (gone, on_the_board[gone.name])
        for gone in gone_paths
        if on_the_board.get(gone.name) not in (None, gone)
    ]
    restaged = sum(1 for gone, target in moved if plan.follow_in_git(gone, target))
    return f"{restaged} ledger move(s) git had recorded as bare deletions staged" if restaged else ""


def _reconcile_scattered_ledger_copies(ctx: GitContext) -> str:
    """Copies of one task that older transitions left behind in sibling worktrees.

    Until 1.62.0 a transition moved the copy the command could see and no other, so a task
    closed from a worktree stayed `next` or `paused` in every sibling — and `done` reported
    success over a task that went on showing as waiting (#212). Where the tree that held
    the only closure was later removed, the closure went with it (#210).
    """
    from . import plan

    moved = plan.reconcile_copies(ctx)
    return f"{moved} stale ledger copy(ies) brought up to the state the board shows" if moved else ""


def _untrack_the_ledger(ctx: GitContext) -> str:
    """Take the task ledger out of git's index, in the tree this session starts in.

    Every session in the clone writes cards into the one checkout they all share, and while
    those files were TRACKED that shared tree carried 67 modified cards belonging to a dozen
    branches. `git merge --ff-only` refuses over them, so the tree lags `origin/main`, so its
    suite is red on code nobody present wrote, so the Stop gate refuses a session whose work
    is already merged — #216, #217 and #218 in one chain, and #219 is the chain itself.

    The cards do not move. They stay in the main checkout, which is the tree that outlives
    every other and is why v1.60.0 put them there; what changes is that git stops carrying
    them. `hide` writes the exclude rule so new ones are invisible from birth, and this takes
    the ones already in the index out of it.

    `--cached`: the files stay on disk, every one of them, and the only thing that happens in
    git is a staged deletion the founder commits with whatever they commit next. Nothing is
    lost and nothing needs to be restored — `git restore --staged` puts the index back if
    they disagree. Reversibility is the whole reason this is `--cached` and not `rm`.

    A tree whose index git would not write — an `index.lock` held by an editor or a sibling
    for a moment — leaves the step unfinished rather than done: counted as done, it was
    never run again, and that clone kept its ledger in git for good.

    This tree's index and no other. It ran over every tree of the clone, which wrote a
    staged deletion into the index of sessions that were live in theirs, and their next
    commit carried it into a pull request about something else (#254). Each of those trees
    has it taken out by the session that starts there (`keep_the_ledger_out`).
    """
    from . import worktree

    worktree.hide(ctx)
    counts = [untrack_ledger(ctx, ctx.worktree_root)]
    said = _untracked_note(sum(count for count in counts if count > 0))
    if any(count < 0 for count in counts):
        # A tree whose index git refused — its lock held by an IDE or a sibling mid-commit —
        # is not done. Recorded as done anyway, the ledger stayed in that tree's index for
        # good, because a repair recorded once is never run again.
        raise Unfinished(said)
    return said


def keep_the_ledger_out(ctx: GitContext) -> str:
    """The repair above, asked again on EVERY session start, of the session's own tree.

    The repair runs once per clone, in the trees that exist that day, and records itself
    done. A tree added later from a trunk that still tracked the cards had them in its index
    again, and so did one that checked out or pulled a branch carrying them, and the tree's
    next commit kept them in git (#219). Taken out here, the deletion goes with that commit
    instead. One `ls-files` when there is nothing to take out, which is every start after
    the first.
    """
    return _untracked_note(max(0, untrack_ledger(ctx, ctx.worktree_root)))


def _unstage_what_another_tree_staged(ctx: GitContext) -> str:
    """Card deletions a transition run from ANOTHER tree staged in a worktree's index.

    Until 1.73.0 a transition moved every copy of a card and took each one out of the index
    of the tree it sat in. Seventy-three cards closed from the main checkout left fourteen
    staged deletions in every worktree of the clone, a live sibling's with an open pull
    request among them, and that session's next `git commit` carried them into a pull
    request about something else (#254).

    Only the shape a transition leaves: the card is gone from the path git still records and
    sits under the same file name in another state of that tree's ledger. A deletion with no
    card left on disk may be one somebody meant, and one whose file is still there is the
    tree's own untracking (decision 0018); both stay as they are. Not the main checkout,
    whose sessions take every card out of its index at start and whose staged deletion is
    what keeps the cards on its disk through the pull that untracks them; not the caller's
    own tree, whose deletions are its own.

    Index only: `git reset` puts back the entry HEAD has and touches no file. The card stays
    where the transition put it, and a commit in that tree no longer carries anything of it.
    This writes other trees' indexes once, to take back what this plugin wrote there.
    """
    from . import worktree

    try:
        skipped = {hostos.resolve(worktree.main_checkout(ctx)), hostos.resolve(ctx.worktree_root)}
    except Exception:  # noqa: BLE001 - an unlistable clone has no sibling to repair
        return ""
    unstaged = 0
    refused = False
    for tree in _trees_of(ctx):
        if hostos.resolve(tree) in skipped:
            continue
        moved = _staged_by_a_move(tree)
        if not moved:
            continue
        done = subprocess.run(
            ["git", "reset", "-q", "--", *moved],
            cwd=str(tree), capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=120,
        )
        if done.returncode == 0:
            unstaged += len(moved)
        else:
            refused = True
    said = (f"{unstaged} card deletion(s) another tree had staged in a worktree's index "
            "taken back out of it" if unstaged else "")
    if refused:
        # An index held by a sibling mid-commit for a moment is not done: recorded as done,
        # its deletions would ride into that sibling's next commit after all.
        raise Unfinished(said)
    return said


def _withdraw_messages_that_were_never_work(ctx: GitContext) -> str:
    """Cards older versions opened from a founder's message that no work ever followed.

    Until 1.73.0 a session's first message opened a card whatever it said, and so did every
    question after it: twenty-one of one board's 156 open cards were «статус», «тебя можно
    закрывать?», «не в тот чат отправил» and an idle notice, and nobody closed them (#256).
    A Stop now withdraws the card its turn did not plan; this applies that rule once to the
    cards already there — exactly as a message opened them, opened by a session no longer
    live. A live session's goes at its own next Stop. Moved to `withdrawn/`, never deleted.
    """
    from . import hookio, plan, sessions

    live = {hookio.harness_of(record.session_id, record.worktree)
            for record in sessions.live_sessions(ctx)}
    openers = {task.opened_by for task in plan.load_all(ctx, plan.NEXT)
               if task.source == plan.FROM_THE_FOUNDER and task.opened_by}
    taken = sum(len(plan.withdraw_unplanned(ctx, opener)) for opener in sorted(openers - live))
    return f"{taken} card(s) a message opened and no work followed taken off the board" \
        if taken else ""


def _name_who_paused_a_card(ctx: GitContext) -> str:
    """Cards paused before a pause said who set them down.

    A pause clears the owner, and until 2.2.0 it wrote nobody in its place, so the Stop gate
    reads such a card as nobody's: a turn ending on it is asked for a green suite and sent
    to `claim` it back (#264). A card keeps the branch it was claimed on, and the session
    working on that branch is the one that paused it. Named where exactly one live session
    is on it; where none is, or more, the card goes on naming nobody, and pausing it again
    names whoever does. Its time is left alone: it is the moment of the pause.
    """
    from . import plan, sessions

    live = sessions.live_sessions(ctx)
    named = 0
    for card in plan.load_all(ctx, plan.PAUSED):
        on_it = [record for record in live if card.branch and record.branch == card.branch]
        if len(on_it) == 1:
            named += bool(plan.name_the_pauser(ctx, card.id, on_it[0].session_id))
    return f"{named} paused card(s) given the session that paused them" if named else ""


def _clear_blockers_off_cards_not_paused(ctx: GitContext) -> str:
    """Cards carrying the blocker of a pause they have since left.

    Until 2.15.0 every move kept a card's blocker, so one paused and then claimed carried it
    into `doing` and on into `done`, and `show` said WAITING ON over work in flight and over
    work finished (#307). Only a paused card waits on anything; each copy elsewhere loses the
    line, its time and everything else kept.
    """
    from . import plan

    cleared = plan.clear_blockers_off_pause(ctx)
    return f"{cleared} card(s) no longer paused had the blocker of their pause taken off" \
        if cleared else ""


def _hand_a_resumed_chat_the_records_it_wrote(ctx: GitContext) -> str:
    """Records of a resumed chat that still name its CLI from before the resume.

    Until this version the chat's own calls in a tree it went back into wrote that CLI's record
    as the old CLI's, and the record stood live, another process of the chat, for as long as the
    old CLI ran: the tree, the merge in it and the card were refused to the chat (#312). The fix
    stamps the chat's CLI from here on, and only onto a record of its past; one written since
    the resume reads as the present, so these are stamped once, here
    (`sessions.taken_back_from_the_past`).
    """
    from . import sessions

    moved = sessions.taken_back_from_the_past(ctx)
    return (f"{moved} record(s) of a resumed chat named its CLI from before the resume; they "
            "name the one it runs in now") if moved else ""


def _refresh_what_pull_requests_are_blocked_by(ctx: GitContext) -> str:
    """Open pull requests the founder's status line calls blocked by what an older gate listed.

    The list is written once, at the hand-off, and until 2.15.0 nothing wrote it again: one
    handed off with a file outside it, or a run the founder's message stopped, read as blocked
    to its merge, and still does once this version merges it (#309). Judged again in each tree
    whose branch has one, where the merge would be judged; a branch no tree has stays as it is.
    Every tree git lists, or none and the repair left for the next start where it cannot.
    """
    from . import gitpolicy, pullrequest
    from .gitctx import resolve

    refreshed = 0
    for root in gitpolicy.working_trees(ctx):
        try:
            tree = resolve(root)
        except Exception:  # noqa: BLE001 - a tree that cannot be read keeps what it had
            continue
        refreshed += pullrequest.refresh_blockers(tree, tree.branch)
    return f"{refreshed} open pull request(s) judged again for what blocks them" \
        if refreshed else ""


def _mark_pull_requests_closed_by_a_branch_gone(ctx: GitContext) -> str:
    """Closed records whose only reason was a branch gone from this clone, marked as such (#325).

    Until this version a deleted local branch closed the pull request on record for it, though
    GitHub had it open under the name the branch was pushed as, and the founder's `+merge` could
    never name it again. Marked `GONE`, the record stays off the board and its number is one a
    word names once it is put to them.
    """
    from . import pullrequest

    marked = pullrequest.closed_as_gone(ctx)
    return f"{marked} pull request(s) closed only by a branch gone from this clone, " \
        "named by the founder's word again" if marked else ""


def _staged_by_a_move(tree: Path) -> list[str]:
    """Card paths staged as deleted in `tree` whose card a transition moved inside it."""
    from . import plan

    listed = _git_out(tree, ["-c", "core.quotePath=false", "diff", "--cached", "--name-only",
                             "-z", "--diff-filter=D", "--", _LEDGER_PATH])
    base = tree.joinpath(store.TIER_A_DIRNAME, plan.PLAN_DIR)
    moved: list[str] = []
    for rel in (name for name in listed.split("\0") if name.strip()):
        gone = PurePosixPath(rel)
        if hostos.exists(tree / rel):
            continue
        if any(hostos.is_file(base / state / gone.name) for state in plan.STATES):
            moved.append(rel)
    return moved


def untrack_ledger(ctx: GitContext, tree: Path) -> int:
    """Take whatever of the ledger ONE tree's index still holds out of it. How many files,
    or -1 when git refused that tree's index, so the repair can say it is not finished."""
    listed = _git_out(tree, ["ls-files", "-z", "--", _LEDGER_PATH])
    names = [name for name in listed.split("\0") if name.strip()]
    if not names:
        return 0
    from . import worktree

    # The rule first, so the cards go from tracked to hidden and never show as untracked.
    worktree.hide(ctx)
    # `-z` on the READ, never on the removal: `git rm` accepts it only with
    # `--pathspec-from-file`, so passing it there failed the whole call and the repair
    # reported nothing while nothing had happened. Found by running it, not by reading.
    done = subprocess.run(
        ["git", "rm", "--cached", "--quiet", "--", *names],
        cwd=str(tree), capture_output=True,
        encoding="utf-8", errors="surrogateescape", timeout=120,
    )
    return len(names) if done.returncode == 0 else -1


def _untracked_note(untracked: int) -> str:
    if not untracked:
        return ""
    return (f"{untracked} ledger file(s) taken out of git's index and left on disk; "
            "commit the staged deletion when you next commit")


def _finish_removals_done_by_hand(ctx: GitContext) -> str:
    """Trees a session removed itself and could not clean up after.

    The removal succeeds and strands the session: the shell is left in a directory that is
    gone, and Claude Code refuses every git command from there because the session is
    isolated in that worktree. So the registration, the branch and the database stay, and
    the session that made all three can do nothing about any of it (#224).

    The state is already on the founder's machine — this repair is how it leaves, on the
    next session start, without anybody being asked. It only ever touches records this
    plugin wrote for trees that are no longer on disk.
    """
    from . import worktree

    cleaned = worktree.finish_removals(ctx)
    if not cleaned:
        return ""
    shown = ", ".join(cleaned[:3])
    more = f" (+{len(cleaned) - 3} more)" if len(cleaned) > 3 else ""
    return f"finished the cleanup of {len(cleaned)} item(s) left by a removed worktree: {shown}{more}"


_CHECKPOINTS = f"{store.TIER_A_DIRNAME}/checkpoints"


def _carry_checkpoints_out_of_trees(ctx: GitContext) -> str:
    """Checkpoints earlier versions wrote into worktrees, moved to where they are read now.

    Each one was an untracked file in its tree, and `git worktree remove` without `--force`
    refuses a tree holding one: the reaper never cleared it, a finished tree never removed
    itself, and nothing named it, because `stranded()` exempts `.claude/`. Every tree of the
    clone rather than this one's, since a tree whose session is gone starts no session to
    repair itself. A checkpoint git tracks is somebody's commit and stays where it is.
    """
    from . import gitpolicy, worktree

    home = store.checkpoint_dir(ctx)
    main = hostos.resolve(worktree.main_checkout(ctx))
    moved = sum(_carry_checkpoints_of(tree, home) for tree in gitpolicy.working_trees(ctx)
                if tree != main)
    return f"{moved} checkpoint(s) moved out of the worktrees they kept from being removed" \
        if moved else ""


def _carry_checkpoints_of(tree: Path, home: Path) -> int:
    """Move one tree's untracked checkpoints to `home`. How many moved."""
    tracked = set(subprocess.run(
        ["git", "ls-files", "--", _CHECKPOINTS], cwd=str(tree), capture_output=True,
        encoding="utf-8", errors="surrogateescape", timeout=60,
    ).stdout.splitlines())
    moved = 0
    for path in sorted((tree / _CHECKPOINTS).glob("*.md")):
        if f"{_CHECKPOINTS}/{path.name}" in tracked or hostos.exists(home / path.name):
            continue
        try:
            store.ensure_dir(home)
            hostos.replace(path, home / path.name)
        except OSError:
            continue
        moved += 1
    return moved


def _carry_attempts_out_of_trees(ctx: GitContext) -> str:
    """Attempts filed in worktrees where git ignores them, moved to the main checkout.

    Each was a file its tree's removal deletes without a word, and one the main checkout's
    list never showed. New ones are written to the main checkout (`attempts.attempts_dir`);
    these are the ones already there, in every tree of the clone. One git tracks is
    somebody's commit and stays, and so does one in a tree where the folder is not ignored:
    git refuses to remove that tree over it.
    """
    from . import attempts, gitpolicy, worktree

    main = hostos.resolve(worktree.main_checkout(ctx))
    home = main / store.TIER_A_DIRNAME / attempts.ATTEMPTS_DIR
    moved = 0
    for tree in gitpolicy.working_trees(ctx):
        if tree != main and attempts.ignored_in(tree):
            moved += _carry_attempts_of(tree, home)
    return f"{moved} attempt(s) moved out of worktrees that ignore them" if moved else ""


def _carry_attempts_of(tree: Path, home: Path) -> int:
    """Move one tree's ignored attempts to `home`, under the tree's name where `home` has
    another file of that name. How many moved."""
    from . import attempts

    moved = 0
    for path in sorted((tree / store.TIER_A_DIRNAME / attempts.ATTEMPTS_DIR).glob("*.md")):
        target = home / path.name
        if hostos.exists(target):
            target = home / f"{path.stem}-{tree.name}.md"
        try:
            store.ensure_dir(home)
            hostos.replace(path, target)
        except OSError:
            continue
        moved += 1
    return moved


_LEDGER_PATH = ".claude/claude-bestpractice/plan"


def _carry_cards_only_a_tree_holds(ctx: GitContext) -> str:
    """Cards only a linked tree holds, carried to the main checkout (decision 0106).

    Each went with its tree: the ledger folder is ignored, and an ignored file of this plugin's
    never keeps a tree. Repair 0012 carried them from one tree per clone. Every tree now; a card
    whose number a different card holds in the main checkout stays, and keeps its tree.
    """
    from . import plan, worktree

    main = worktree.main_checkout(ctx)
    moved, left = 0, 0
    for tree in _trees_of(ctx):
        if tree != main:
            carried, kept = plan.carry_home(ctx, tree)
            moved, left = moved + carried, left + len(kept)
    said = [f"{moved} card(s) only a linked tree held, moved to the main checkout"] if moved else []
    if left:
        said.append(f"{left} left in their trees: a different card holds the number")
    return "; ".join(said)


def _trees_of(ctx: GitContext) -> list[Path]:
    """Every working tree of this clone on disk. Raises `GitError` when git cannot list them:
    this tree alone, which it answered with, recorded a repair of every tree done after one
    (decision 0105). `_repair_pending` leaves a repair that raised for the next start."""
    from . import gitpolicy

    return [t for t in gitpolicy.working_trees(ctx) if hostos.is_dir(t)] or [ctx.worktree_root]


def _git_out(tree: Path, args: list[str]) -> str:
    """One read-only git call in one tree. Empty on any failure, which repairs treat as none."""
    try:
        done = subprocess.run(
            ["git", *args], cwd=str(tree), capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=60,
        )
    except OSError:
        return ""
    return done.stdout if done.returncode == 0 else ""


def drop_untracked(tree: Path, paths: list[Path]) -> int:
    """Remove from `tree` each file of `paths`, or under a directory of them, that git does not
    track there, and the directories that leaves empty. How many files went.

    The one way a repair deletes in a working tree. A tracked file is the founder's commit:
    deleted, it sits in every tree as ` D` that no card claims, and the Stop gate refuses the
    turn (repairs 0070, 0072). Nothing goes when git cannot list what it tracks."""
    tracked = _tracked(tree, paths)
    if tracked is None:
        return 0
    gone = [path for given in paths
            for path in ([given] if hostos.is_file(given) else store.files_under(given))
            if hostos.resolve(path) not in tracked]
    for path in gone:
        path.unlink(missing_ok=True)
    for given in paths:
        # Bottom up, and past a directory gone mid-walk, which `rglob` raises on (#340).
        for here, _dirs, _files in os.walk(given, topdown=False):
            with contextlib.suppress(OSError):
                os.rmdir(here)
    return len(gone)


def _tracked(tree: Path, paths: list[Path]) -> set[Path] | None:
    """The files of `paths` git tracks in `tree`, resolved; None when git cannot say."""
    try:
        listed = subprocess.run(["git", "ls-files", "-z", "--", *(str(p) for p in paths)],
                                cwd=str(tree), capture_output=True, timeout=60)
    except OSError:
        return None
    if listed.returncode != 0:
        return None
    return {hostos.resolve(tree / os.fsdecode(name)) for name in listed.stdout.split(b"\0") if name}


def _drop_the_compaction_demand_marker(ctx: GitContext) -> str:
    """The roll of sessions a `PreCompact` block had already interrupted.

    That block is gone. It could not be answered — the event refuses a compaction without
    ever calling the model, so the instruction reached the founder alone and cancelled the
    `/compact` they had just typed. The file it kept is now read by nothing, and state
    nothing reads is state the next reader has to work out the meaning of.

    The founder upgrades on top of a clone that ran the old hook, so the file is sitting
    in every one of them.
    """
    path = store.tier_b(ctx, "compaction-notes-demanded.json")
    if not hostos.exists(path):
        return ""
    path.unlink()
    return "dropped the compaction demand's marker; a manual /compact is no longer blocked"


def _put_back_what_a_reindex_stranded(ctx: GitContext) -> str:
    """The inbox an interrupted `claude-bp-reindex` left beside Tier B.

    Until this release one log torn inside a multibyte character made the purge raise
    after its `rmtree` and before its put-back, so the queued notes it had set aside stayed
    in `.claude-bestpractice.carry/`, read by nothing, until the next reindex deleted them.
    """
    back = store.restore_carried(ctx)
    if not back:
        return ""
    return (f"{', '.join(sorted(set(back)))} set aside by an interrupted `claude-bp-reindex` "
            "is back where sessions read it")


def _put_back_a_config_set_aside(ctx: GitContext) -> str:
    """The founder's `config.json`, moved aside by repair 0002 when it did not parse.

    A byte-order mark was enough (PowerShell 5.1 writes one), so a committed config that
    every reader now takes sat as `config.json.broken`, with `git status` showing the
    founder's file deleted. Put back only where nothing has taken its place: a config
    written since is their newer word, and the old one stays beside it for them to read.

    Every tree, because 0002 ran in whichever one started first and this runs once a clone.
    """
    from . import config

    restored = 0
    for tree in _trees_of(ctx):
        current = tree / store.TIER_A_DIRNAME / config.CONFIG_NAME
        aside = current.with_suffix(".json.broken")
        if hostos.is_file(aside) and not hostos.exists(current):
            hostos.replace(aside, current)
            restored += 1
    if not restored:
        return ""
    return (f"config.json set aside by an earlier upgrade is back in {restored} tree(s); "
            "if it still does not parse, the board says so")


def _take_the_push_gate_out_of_shared_hooks(ctx: GitContext) -> str:
    """This plugin's pre-push hook, in a hooks directory every repository reads.

    A global core.hooksPath was honoured as if it named this repository's own hooks, so
    `claude-bp-ci local`, `init`, setup, every session start — and the doctor, which the
    installer runs before it registers anything — wrote a hook carrying ONE repository's
    checks where git runs hooks for ALL of them, moving the founder's own hook aside. Every
    other repository's push then ran this one's suite and was refused on it.

    Taken out and the founder's hook put back, as `claude-bp-ci off` would, but without the
    opt-out `off` records: nobody declined the gate, it was only ever in the wrong place.
    """
    from . import ci

    if not ci.shared_hooks(ctx) or not ci.installed(ctx):
        return ""
    where = ci.hooks_dir(ctx)
    ci.take_out(ctx)
    return f"took this plugin's pre-push hook out of {where}, which every repository reads"


def _unchain_a_hook_that_calls_itself(ctx: GitContext) -> str:
    """A copy of this plugin's own hook at the name it chains the founder's hook under.

    Sessions that started together each armed the gate, and looking and moving were not
    one step: a session that looked before a sibling wrote the hook moved that hook onto
    the founder's. Their hook was gone from that moment, and what was left ran itself on
    every push — `sh` forking until somebody killed it. The hook no longer runs a chained
    copy of itself, and this takes the copy away; there is nothing of theirs left to restore.
    """
    from . import ci

    chained = ci.hooks_dir(ctx) / ci.DISPLACED_NAME
    if not ci.our_hook(chained):
        return ""
    chained.unlink()
    return f"removed {chained.name}: a copy of this plugin's own pre-push hook it was chaining as yours"


def _drop_an_empty_quarantine_block(ctx: GitContext) -> str:
    """The quarantine block `claude-bp adopt` wrote, empty, into a settings file it had
    nothing to take from.

    Adopt counted what it parked across both settings files, so settings.json having a
    hook to park was enough to rewrite settings.local.json as well: reformatted, and given
    an empty `_claudeBestpracticeQuarantined`. The block goes. The 0644 it was written with
    stays, because it cannot be told from a mode the founder chose.
    """
    from . import conflicts

    cleaned = conflicts.drop_empty_quarantine(ctx)
    return f"dropped an empty quarantine block from {', '.join(cleaned)}" if cleaned else ""


def _drop_the_hook_under_a_literal_tilde(ctx: GitContext) -> str:
    """The pre-push hook written into a directory literally named `~` inside a tree.

    `core.hooksPath=~/.githooks` was read without expanding the tilde, so the hook went to
    `<tree>/~/.githooks/pre-push`: a file git never runs, which `claude-bp-ci status` reported
    as the gate being ON and `git status` listed as untracked. The reader expands it now and
    installs where git looks; this takes away what the old one left, and only that.
    """
    from . import ci

    raw = _git_out(ctx.worktree_root, ["config", "--get", "core.hooksPath"]).strip()
    if not raw.startswith("~"):
        return ""
    removed = [tree for tree in _trees_of(ctx) if _drop_stray_hook(tree, tree / raw / ci.HOOK_NAME)]
    if not removed:
        return ""
    return f"removed the pre-push hook written into a directory named {raw} in {len(removed)} tree(s)"


def _drop_stray_hook(tree: Path, hook: Path) -> bool:
    """Delete one hook of ours and the directories it alone kept, up to the tree. True when done."""
    from . import ci

    try:
        if ci.MARKER not in hook.read_text(encoding="utf-8", errors="replace"):
            return False
        hook.unlink()
    except OSError:
        return False
    for directory in (hook.parent, *hook.parent.parents):
        if directory == tree or not directory.is_relative_to(tree):
            break
        try:
            directory.rmdir()
        except OSError:
            break
    return True


def _forget_numbers_carried_to_the_next_pull_request(ctx: GitContext) -> str:
    """Open obligations filed under the number of their branch's previous pull request.

    Until this release `opened` filled a new obligation's number from the branch's last
    record whenever the call carried none — every `gh pr create` — so the second pull
    request on a branch whose first had merged went on the board as the first one's number,
    and a merge of the real one was matched against a number nothing open carries. The fix
    stops new ones; a record already filed that way stays until it is settled, up to thirty
    days, so it is told it does not know its number, which is the truth.
    """
    from . import pullrequest

    path = store.tier_b(ctx, pullrequest.PR_FILE)
    rows = [row for row in store.read_jsonl(path) if isinstance(row, dict) and row.get("branch")]
    # (branch, number) of every pull request that was merged or closed, and each branch's
    # latest record — the file is append-only, so a later row supersedes.
    spent = {(str(row["branch"]), str(row.get("number"))) for row in rows
             if row.get("state") != pullrequest.OPEN}
    latest = {str(row["branch"]): row for row in rows}
    carried = [row for branch, row in latest.items()
               if row.get("state") == pullrequest.OPEN and row.get("number")
               and (branch, str(row["number"])) in spent]
    for row in carried:
        store.append_jsonl(path, {**row, "number": 0})
    return (f"{len(carried)} open pull request(s) had the number of the branch's previous one; "
            "forgotten until the real one is learned") if carried else ""


def _forget_a_red_suite_that_never_ran(ctx: GitContext) -> str:
    """A red-suite record written for a run that never reached the code.

    Until 1.69.0 `python3 -m pytest` on an interpreter without pytest — the commonest shape
    of a project whose pytest lives in its own virtualenv — was read as a failing suite: its
    `No module named pytest` was filed here, put on every board as "fix it before new work"
    and held against every merge. The gate reads it as a missing runner now, so nothing it
    runs writes one again; and nothing it runs clears the one already written either, since
    the command that wrote it cannot pass on the interpreter it failed on.

    Only a record whose own output names the module after its own `-m`. A red suite that
    failed for anything else stays exactly as it was.
    """
    from . import evidence

    entry = evidence.red(ctx)
    if not entry:
        return ""
    command = [str(part) for part in entry.get("command") or []]
    absent = evidence._absent_module(command, str(entry.get("tail") or ""))
    if not absent:
        return ""
    store.tier_a(ctx, evidence.RED_SUITE_FILE).unlink(missing_ok=True)
    return (f"dropped the red-suite record for `{' '.join(command)}` — `{absent}` was not "
            "installed, so that run never reached the code")


def _forget_a_red_suite_of_lost_connections(ctx: GitContext) -> str:
    """A red record of the gate's own pytest whose every broken test lost a connection to a
    server it uses, or had it refused.

    Until 2.10 such a run was filed red: behind Docker's proxy on WSL the shared database
    dropped connections, 146 tests ERRORed at setup in different files on every run, and the
    record held a merge the founder had said `+merge` to (#289). The gate files no such record
    now, and the one already written could be cleared only by a pass on that same database.

    Read off the reports the gate kept of that run, under `test-reports/<suite>/gate-run/`, the
    first run and the second run of its errors alike. Only where every test that broke in them
    broke that way; a record whose reports are gone, or say anything else, stays as it was.
    Revision 2 counts a FAILURE whose exception lost its connection in the test's body, as the
    gate now does (#339): the first took 54 such ERRORs beside 1 such FAILURE for the code's (#355).
    """
    from . import evidence

    entry = evidence.red(ctx)
    if not entry or [str(part) for part in entry.get("command") or []] != ["pytest"]:
        return ""
    if not _every_break_a_lost_connection(_kept_reports(ctx, str(entry.get("path") or ""))):
        return ""
    store.tier_a(ctx, evidence.RED_SUITE_FILE).unlink(missing_ok=True)
    suite = f" in {entry['path']}" if entry.get("path") else ""
    return (f"dropped the red-suite record of the gate's pytest{suite}: every test that broke "
            "had lost its connection to a server, so the run never reached the code")


def _drop_drafts_nobody_typed(ctx: GitContext) -> str:
    """Decision drafts 2.11 made from text no person typed.

    `drafts.user_turns` took every user record of the transcript, so a task's notification, a
    command's expanded text and a hook's line were drafted as the founder's decisions: on one
    founder's clone `claude-bp status` said 730 drafts were waiting, and the newest of them were
    `<task-notification>` rows and the instructions `/loop` expands to, and many of the rest
    another session's message. The reader takes only the founder's own messages now; this drops
    the drafts it left, and keeps every draft of a person's words and every one already resolved.
    """
    from . import drafts

    dropped = drafts.drop_what_nobody_typed(ctx)
    return f"{dropped} decision draft(s) made from text nobody typed dropped" if dropped else ""


def _kept_reports(ctx: GitContext, suite: str) -> list:
    """The reports the gate kept of its last run of the suite at `suite` that broke, each as
    `evidence.parse_artifact` reads it: None for one it cannot."""
    from . import evidence, witness

    where = [part for part in Path(suite).parts if part not in ("", ".")]
    kept = store.tier_a(ctx, evidence.REPORTS_DIR, *where, witness.KEPT_DIR)
    return [evidence.parse_artifact(path) for path in sorted(kept.glob("*.xml"))]


def _every_break_a_lost_connection(reports: list) -> bool:
    """Do these reports, every one readable, hold a test that broke, and did each test that broke
    break on a lost or refused connection, at setup or in its body?"""
    if not reports or None in reports:
        return False
    return (all(report.failed == report.disconnected for report in reports)
            and any(report.failed for report in reports))


# What make prints when this repository's own `needs-pytest` guard stops `make test`.
_THE_PYTEST_GUARD_STOPPED_MAKE = re.compile(r"\[Makefile:\d+: needs-pytest\] Error \d+")


def _forget_a_red_suite_the_pytest_guard_left(ctx: GitContext) -> str:
    """A red-suite record of `make test` that this repository's `needs-pytest` guard stopped.

    The guard refuses to start the suite without pytest, because the Stop gate the suite tests
    drives `python3 -m pytest`. Until 2.5.0 it said so in words the gate did not read as a
    missing runner, so a machine without pytest filed `make test` as red with no test run,
    and nothing could clear it: this repository's suite outlives the Stop hook, and the
    pre-push hook runs `make check`. The guard says `pytest: not found` now.

    Only a record of no test executed whose output is that guard stopping make; every other
    repository has no such guard, and a suite that ran and failed stays red.
    """
    from . import evidence

    entry = evidence.red(ctx)
    if not entry or int(entry.get("executed") or 0):
        return ""
    if not _THE_PYTEST_GUARD_STOPPED_MAKE.search(str(entry.get("tail") or "")):
        return ""
    store.tier_a(ctx, evidence.RED_SUITE_FILE).unlink(missing_ok=True)
    return (f"dropped the red-suite record for `{' '.join(entry.get('command') or [])}` — its "
            "`needs-pytest` guard stopped it before any test ran")


def _let_go_of_what_dead_runs_left(ctx: GitContext) -> str:
    """Tokens of verification runs that were killed, and inboxes of sessions that are gone.

    A run retires its token when it ends; one killed with the Stop hook, which is how a run the
    founder interrupts ends since decision 0046, never did: 170 empty files on one machine. An
    inbox is read by its session's next tool call, and a session that never made one left its
    box behind: 362 files of 120 sessions, none of them live.
    """
    from . import evidence, inbox

    tokens = evidence.retire_stale_nonces(ctx)
    boxes = inbox.drop_unread_boxes(ctx)
    if not tokens and not boxes:
        return ""
    return f"let go of {tokens} token(s) of killed runs and {boxes} inbox(es) of gone sessions"


def _cut_the_logs_down_to_what_is_live(ctx: GitContext) -> str:
    """Pull requests merged long ago still recorded open, and logs grown without a limit.

    A squash leaves no ancestor and the branch stays checked out, so sixteen of one clone's
    eighteen open records were pull requests GitHub had merged; the pull-request log held 1,016
    rows for 281 branches, the open items 1,298 for 848, and 256 of 290 green records were about
    branches deleted after their merge. Each log now compacts itself past a size; this does the
    first cut at once, after settling what the trunk's history says was merged.
    """
    from . import board, evidence, pullrequest

    settled = len(pullrequest.reconcile(ctx))
    rows = pullrequest.compact(ctx) + board.compact_items(ctx)
    records = evidence.forget_gone_branches(ctx)
    if not (settled or rows or records):
        return ""
    return (f"settled {settled} pull request(s) the trunk already has, dropped {rows} log row(s) "
            f"nothing reads and {records} record(s) of branches that are gone")


def _scrub_what_a_failing_suite_printed(ctx: GitContext) -> str:
    """Credentials a failing suite printed, already written where the gate records failures.

    Until 1.69.0 the end of a failing run's output went unscrubbed into the red-suite record,
    and through the reason of an unverified finish into its attempt, the unverified-finish
    marker and the open item — a DSN carrying a production password among them, in files
    under `.claude/` that are untracked and not ignored. The gate scrubs before it writes
    now; this scrubs what it wrote before, and changes nothing else in those files.
    """
    from . import board

    fixed = _scrub_red_record(ctx) + _scrub_unverified_attempts(ctx)
    for name, field in (("unverified.jsonl", "reason"), (board.OPEN_ITEMS_FILE, "text")):
        fixed += _scrub_field(store.tier_b(ctx, name), field)
    return f"scrubbed what a failing suite had printed out of {fixed} record file(s)" if fixed else ""


def _scrub_red_record(ctx: GitContext) -> int:
    from . import evidence, redact

    path = store.tier_a(ctx, evidence.RED_SUITE_FILE)
    entry = store.read_json(path, default=None)
    tail = entry.get("tail") if isinstance(entry, dict) else None
    if not isinstance(tail, str) or redact.scrub(tail) == tail:
        return 0
    store.write_json(path, {**entry, "tail": redact.scrub(tail)}, mode=0o644)
    return 1


def _scrub_unverified_attempts(ctx: GitContext) -> int:
    """The attempts an unverified finish filed — only those; the rest are the session's words."""
    from . import attempts, redact

    fixed = 0
    for path in sorted(attempts.attempts_dir(ctx).glob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "Finished without proof." in text and redact.scrub(text) != text:
            store.atomic_write(path, redact.scrub(text), mode=0o644)
            fixed += 1
    return fixed


def _scrub_field(path: Path, field: str) -> int:
    from . import redact

    rows = store.read_jsonl(path)
    clean = [{**row, field: redact.scrub(row[field])}
             if isinstance(row, dict) and isinstance(row.get(field), str) else row
             for row in rows]
    if clean == rows:
        return 0
    store.rewrite_jsonl(path, clean)
    return 1


def _unstamp_greens_a_changed_tracked_file_could_hide(ctx: GitContext) -> str:
    """Green records stamped by a tree hash that let a changed tracked file through.

    Until 1.69.0 `tree_hash` read a modified TRACKED file as clean when its name matched an
    artifact glob or it sat under a byproduct directory, so a green observed with such a file
    changed was stamped with HEAD's tree — and the pre-push hook skips its run for a tree on
    record as green. Which stamps were written that way cannot be told from the stamp, so
    every stamp written before goes. The cost is one push-time run per branch, which is the
    direction the stamp is allowed to be wrong in.

    Not a stamp a gate of 1.69.0 or later wrote, as its `gate` says: it cannot carry the
    defect, and since decision 0120 the stamp is what tells a merge its head passed. Taken off
    a green recorded in the minutes before the first session start, a correct pass of the very
    commit being merged stood for nothing.
    """
    from .upgrade import version_key

    unstamped = 0
    for path in sorted(store.tier_b(ctx, "green").glob("*.json")):
        record = store.read_json(path, default=None)
        if not isinstance(record, dict) or \
                version_key(str(record.get("gate") or "0")) >= version_key("1.69.0"):
            continue
        if record.get("tree") or record.get("passed_trees"):
            store.write_json(path, {k: v for k, v in record.items()
                                    if k not in ("tree", "passed_trees")}, mode=0o644)
            unstamped += 1
    if not unstamped:
        return ""
    return f"{unstamped} green record(s) will be run once more before they excuse a push"


def _drop_the_shared_verification_token(ctx: GitContext) -> str:
    """The one token file every worktree's verification run used to share.

    Nothing reads it now: each run holds a token of its own under `verifying/`. The file on
    disk is the last clean re-run's, which never deleted it.
    """
    path = store.tier_b(ctx, "verifying.nonce")
    if not hostos.exists(path):
        return ""
    path.unlink()
    return "dropped the verification token every worktree shared; each run now has its own"


def _scrub_what_was_captured_with_a_secret_in_it(ctx: GitContext) -> str:
    """Signals and checkpoints written before the redaction knew every shape of a secret.

    Both are text this plugin captured and scrubbed on its way to disk, and the scrub let
    through a private key's body and END line, a URL password with no user in front of it,
    and a credential an HTTP header carries by name. A batch of ingested signals kept a
    production Redis password and an API key that way, in files that sit untracked in the
    tree. Nothing but that captured text is in either kind of file, so the same pass is run
    over them again; one that is already clean is left as it was.
    """
    from . import redact

    rewritten = 0
    for tree in _trees_of(ctx):
        for folder in (tree / ".claude" / "signals", tree / store.TIER_A_DIRNAME / "checkpoints"):
            for path in sorted(folder.glob("*.md")) if hostos.is_dir(folder) else []:
                # A link is not a file this plugin wrote, whatever it is named.
                if hostos.is_symlink(path):
                    continue
                try:
                    text = path.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                cleaned = redact.scrub(text)
                if cleaned != text:
                    store.atomic_write(path, cleaned, mode=0o644)
                    rewritten += 1
    return (f"took a credential the old redaction missed out of {rewritten} signal or "
            "checkpoint file(s)") if rewritten else ""


def _scrub_the_founders_kept_words(ctx: GitContext) -> str:
    """The founder's messages kept for 14 days (decision 0119), scrubbed at capture by the rules
    of their day, which knew ten formats of a key. Scrubbed again by today's, the formats
    vendored from gitleaks (decision 0142); a clean record is left as it was."""
    from . import verbatim

    folder = store.tier_b(ctx, verbatim.DIRNAME)
    fixed = sum(_scrub_field(path, "text") for path in sorted(folder.glob("*.jsonl"))) \
        if hostos.is_dir(folder) else 0
    return f"scrubbed again the founder's kept words of {fixed} chat(s)" if fixed else ""


def _quote_the_status_line(_ctx: GitContext) -> str:
    """The status line of ours written unquoted from an install path with a space in it.

    A shell split it at the space, so it showed nothing, and installing it again answered
    that it was already there. The same path, quoted, in `~/.claude/settings.json`; the
    founder's own status line is never touched. It belongs to no repository, so whichever
    clone starts first after the upgrade repairs it, and every later run finds nothing.
    """
    from . import limits

    quoted = limits.requote()
    return f"quoted the path of the status line, which a space in it split: {quoted}" if quoted else ""


_CARD_NAME = re.compile(r"^\d{4,}-[^/]*\.md$")
# HEAD's reflog subject for a commit, which records the disk as it is. Every other move of HEAD
# (pull, merge, checkout, reset, rebase, and the commit that concludes a merge) may write out
# the tree it moves to.
_A_COMMIT = re.compile(r"^commit(?: \((?:amend|initial)\))?: ")


def _restore_cards_a_pull_took(ctx: GitContext) -> str:
    """Cards git deleted from the disk when a pull brought in the commit that untracked them.

    To git, taking the ledger out of the index is deleting it, so a clone that still tracks
    its cards and pulls that commit has every one of them removed from its disk. This
    repository's own v1.69.0 untracked its 81 cards and asked the founder to untrack them by
    hand before pulling. Every session start has done that since v1.69.0, but only a pull
    after one was safe. Where git carried this checkout across such a commit, each card it
    took that is missing from every state is written back from the commit before, hidden
    from git like every other card, so the order stops mattering. A card that moved since is
    on the disk already and is never written twice.
    """
    from . import plan, worktree

    main = worktree.main_checkout(ctx)
    lost = _cards_the_ledger_lost(main, _untrackings_this_checkout_crossed(main),
                                  _card_names(plan.plan_dir(ctx)))
    if not lost:
        return ""
    worktree.hide(ctx)
    restored = 0
    for commit, rel in lost:
        body = _git_bytes(main, ["show", f"{commit}^:{rel}"])
        target = main / rel
        if body is None or hostos.exists(target):
            continue
        store.ensure_dir(target.parent)
        store.atomic_write(target, body, mode=0o644)
        restored += 1
    return f"{restored} ledger card(s) a pull took off the disk written back from git's history" if restored else ""


def _untrackings_this_checkout_crossed(main: Path) -> list[str]:
    """Each commit that took the ledger out of git and was crossed here, newest first.

    Such a commit removes cards and leaves none tracked; a card deleted on its own while the
    ledger was still in git was deleted on purpose. Crossing one is what takes the cards off
    a disk: HEAD moves over it from a commit that tracks the ledger, by any move but a
    commit, and git rewrites the ledger to match. HEAD's reflog is the only record git keeps
    of such a move.

    A clone made after the untracking never held the cards, and the clone that committed the
    untracking kept every card on its disk. Neither crossed it, so neither is handed cards it
    never lost, and a card deleted there by hand since stays deleted.
    """
    log = [line.split("\t", 1)
           for line in _git_out(main, ["reflog", "show", "--format=%H%x09%gs", "HEAD"]).splitlines()
           if "\t" in line]
    ledgers = _ledgers_in_git(main, [head for head, _ in log])
    carried: set[str] = set()
    for (new, how), (old, _) in zip(log, log[1:]):
        if old in ledgers and ledgers.get(new) != ledgers[old] and not _A_COMMIT.match(how):
            carried.update(_git_out(main, ["rev-list", new, f"^{old}"]).split())
    if not carried:
        return []
    removals = _git_out(main, ["log", "--no-renames", "--diff-filter=D", "--format=%H", "--",
                               _LEDGER_PATH]).split()
    return [commit for commit in removals
            if commit in carried
            and not _git_out(main, ["ls-tree", "-r", "--name-only", commit, "--", _LEDGER_PATH]).strip()]


def _ledgers_in_git(main: Path, commits: list[str]) -> dict[str, str]:
    """The ledger's tree in each of these commits that tracks one, in one git call however long
    HEAD's reflog has grown. Empty on any failure, which reads as nothing crossed."""
    unique = list(dict.fromkeys(commits))
    if not unique:
        return {}
    try:
        done = subprocess.run(
            ["git", "cat-file", "--batch-check"], cwd=str(main), capture_output=True,
            input="".join(f"{commit}:{_LEDGER_PATH}\n" for commit in unique),
            encoding="utf-8", errors="surrogateescape", timeout=60,
        )
    except OSError:
        return {}
    if done.returncode != 0:
        return {}
    answers = map(str.split, done.stdout.splitlines())
    return {commit: fields[0] for commit, fields in zip(unique, answers) if fields[1:2] == ["tree"]}


def _card_names(base: Path) -> set[str]:
    """The file name of every card on the disk, whichever state it is in.

    The name and not the id, because a card keeps its name for life (a transition moves the
    file and an amendment rewrites it in place) while an id is not unique: two sessions in
    two trees once took the same one, and this repository's history holds both cards 0060.
    """
    return {card.name for card in base.glob("*/*.md") if _CARD_NAME.match(card.name)}


def _cards_the_ledger_lost(main: Path, untrackings: list[str],
                           present: set[str]) -> list[tuple[str, str]]:
    """(commit, path) for each card one of these commits removed that is not on the disk.

    The newest removal of each card wins, since it carries the last version git had.
    """
    lost: list[tuple[str, str]] = []
    seen = set(present)
    for commit in untrackings:
        names = _git_out(main, ["diff-tree", "-r", "-z", "--diff-filter=D", "--name-only",
                                f"{commit}^", commit, "--", _LEDGER_PATH])
        for rel in filter(None, names.split("\0")):
            name = PurePosixPath(rel).name
            if _CARD_NAME.match(name) and name not in seen:
                seen.add(name)
                lost.append((commit, rel))
    return lost


def _git_bytes(tree: Path, args: list[str]) -> bytes | None:
    """One read-only git call whose output is kept byte for byte. None on any failure."""
    try:
        done = subprocess.run(["git", *args], cwd=str(tree), capture_output=True, timeout=60)
    except OSError:
        return None
    return done.stdout if done.returncode == 0 else None


def _let_a_run_as_configured_clear_a_red_suite(ctx: GitContext) -> str:
    """Red-suite records counted by a pytest run that never read the suite's configuration.

    Until 1.69.2 the gate started pytest once, in the suite's directory, under a file of that
    directory or none. A project below it with a configuration of its own was run under none:
    `backend/pyproject.toml` and its `asyncio_mode = "auto"` were never read, and 226 tests
    failed that pass as configured (#230). A workspace member lost the workspace root's
    configuration the same way. The record keeps that run's count as the mark a green has to
    reach, and the run as configured is a different number of tests — 4384 against 4594 on the
    repository that reported it — so no run could clear it; its tree hash would have had it
    re-asserted rather than run again, for the hour after the upgrade.

    Both go, from a record the gate witnessed with pytest over a suite configured apart from
    its own directory, in every tree of the clone. The record stays red, and only a passing
    run of the suite clears it — still held to the count of tests the tree declared when it
    went red.
    """
    fixed = sum(_uncount_a_run_from_the_wrong_place(tree) for tree in _trees_of(ctx))
    return (f"{fixed} red-suite record(s) counted by a pytest run that never read the suite's "
            "configuration can now be cleared by one that does") if fixed else ""


def _uncount_a_run_from_the_wrong_place(tree: Path) -> bool:
    """Drop what one tree's red record took from a run that was not its suite as configured."""
    from . import evidence, witness

    path = tree / store.TIER_A_DIRNAME / evidence.RED_SUITE_FILE
    entry = store.read_json(path, default=None)
    if not isinstance(entry, dict) or entry.get("command") != ["pytest"]:
        return False
    stale = {"executed", "tree_hash"} & set(entry)
    if not stale or not witness.configured_apart(tree / str(entry.get("path") or ""), tree):
        return False
    store.write_json(path, {key: value for key, value in entry.items() if key not in stale},
                     mode=0o644)
    return True


def _take_the_goal_command_off_a_statement(ctx: GitContext) -> str:
    """Statements and unclaimed cards recorded as `/goal <condition>`, the command and all.

    `prompt-capture` took the message as typed, so a session given a goal carried
    "/goal довести v4 до готовности…" as its task: on the board, as the title of the card
    the message opened, and in every refusal quoting it (#236). The fix takes the command
    off at capture; a statement is only replaced when the founder says something new, and
    a session working toward a goal is exactly the one they are not talking to.

    A claimed card is left as its session planned it. Only one still waiting in `next`
    follows the founder's message, and it is renamed the way that message would have.
    """
    from . import plan, sessions

    fixed = 0
    for rec in sessions.load_all(ctx):
        said = sessions.without_the_goal_command(rec.task_statement)
        if said != rec.task_statement:
            sessions.touch(ctx, rec.session_id, task_statement=said)
            fixed += 1
    for task in plan.load_all(ctx, plan.NEXT):
        said = sessions.without_the_goal_command(task.title)
        if task.source == plan.FROM_THE_FOUNDER and said and said != task.title:
            plan.amend(ctx, task.id, title=said)
            fixed += 1
    if not fixed:
        return ""
    return f"{fixed} task statement(s) or card(s) carried the `/goal` command; took it off"


def _close_no_pull_request_items_a_pull_request_answered(ctx: GitContext) -> str:
    """"NO PULL REQUEST" items on the board for a branch whose pull request is on record.

    The Stop gate files one with its demand to open a pull request, and nothing closed it
    once the session did: the board went on saying "NO PULL REQUEST for finished work on X"
    beside "OPEN PULL REQUESTS: #N on X" for the fourteen days an item is kept (#239). Now
    recording the pull request closes it; this closes the ones already on the board.
    """
    from . import pullrequest

    closed = pullrequest.close_answered(ctx)
    if not closed:
        return ""
    return f"{closed} \"NO PULL REQUEST\" item(s) named a branch whose pull request is on record; closed"


def _close_hand_offs_a_settled_pull_request_left(ctx: GitContext) -> str:
    """"PULL REQUEST open on X" items on the board for a branch with no open pull request.

    The Stop gate files one at the hand-off, and nothing closed it once the pull request merged:
    the board said "ready to merge" about pull requests merged minutes before, for the fourteen
    days an item is kept. Now settling one closes it; this closes the ones already there.
    """
    from . import pullrequest

    closed = pullrequest.close_settled_hand_offs(ctx)
    if not closed:
        return ""
    return f"{closed} \"PULL REQUEST open\" item(s) named a pull request already settled; closed"


def _forget_switches_a_second_reader_recorded(ctx: GitContext) -> str:
    """Gate switches asked for before a switch was read the way a grant is (card 0038).

    The reader they were recorded by kept a question, a negation, a fenced block, a paste, a
    quoted line and prose: «стоит ли нам ставить `enabled off`? я думаю не надо» recorded
    `enabled off`, and `claude-bp set enabled off` then wrote it on the founder's word. Which
    of those left standing were said cannot be told now, so every unspent switch goes; the
    grants beside them (`approve:*`) were read by the founder's reader all along and stay.
    """
    from . import config

    dropped: list[str] = []
    with store.guarded_json(store.tier_b(ctx, config.SWITCH_REQUESTS), default={}) as box:
        record = box[0] if isinstance(box[0], dict) else {}
        dropped = sorted(key for key in record if config._a_switch(key))
        for key in dropped:
            record.pop(key)
        box[0] = record
    if not dropped:
        return ""
    return (f"forgot {len(dropped)} gate switch(es) a looser reader recorded, unspent: "
            f"{', '.join(dropped)}; the founder says one again to throw it")


def _forget_a_number_another_tree_opened(ctx: GitContext) -> str:
    """Open obligations stamped with the number of a pull request opened from another tree.

    Until this release a `gh pr create` whose body quoted anything was not read, and neither
    was the `cd <tree>` or `--head` in front of it, so the pull request went on record for the
    branch the session stood on. That branch's record was open already, and the number it
    learned was written over its own: #794's record said #813 (#248). The fix stops new ones.
    Which of the two is the branch's cannot be told here without asking GitHub, so the record
    is told it does not know its number, which is the truth, and a merge from its tree finds
    it by the branch.
    """
    from . import pullrequest

    path = store.tier_b(ctx, pullrequest.PR_FILE)
    rows = [row for row in store.read_jsonl(path) if isinstance(row, dict) and row.get("branch")]
    stamped = _numbers_stamped_while_open(rows)
    latest = {str(row["branch"]): row for row in rows}
    overwritten = [row for branch, row in latest.items()
                   if row.get("state") == pullrequest.OPEN and row.get("number")
                   and len(stamped.get((branch, str(row.get("opened_at"))), ())) > 1]
    for row in overwritten:
        store.append_jsonl(path, {**row, "number": 0})
    return (f"{len(overwritten)} open pull request(s) carried the number of one opened from "
            "another tree; forgotten until the real one is learned") if overwritten else ""


def _numbers_stamped_while_open(rows: list[dict]) -> dict[tuple[str, str], set[str]]:
    """Each number one opening of a branch learned while it stayed open.

    An opening is its branch and the time it was opened, which every later row of it carries.
    A number the branch settled a pull request with is left out, which is also every number a
    row that is not open carries: one the branch's previous pull request settled with is the
    number `opened` used to carry over, which repair 0024 takes back, not a second one.
    """
    from . import pullrequest

    spent = {(str(row["branch"]), str(row.get("number"))) for row in rows
             if row.get("state") != pullrequest.OPEN}
    stamped: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        mark = (str(row["branch"]), str(row.get("number")))
        if row.get("number") and mark not in spent:
            stamped.setdefault((mark[0], str(row.get("opened_at"))), set()).add(mark[1])
    return stamped



def _begin_the_log_of_the_founders_words(ctx: GitContext) -> str:
    """Begin the log the founder's words are read back against, at this upgrade (#251).

    A word the founder sent while a session worked reached no hook, and is read back from the
    transcript from this version on. Never one said before it: that was the previous version's
    to hear, and read back again it could allow a merge nobody asked for.
    """
    from . import founder

    founder.begin(ctx)
    return ""


def _only_runtime_left(dot_git: Path) -> bool:
    """Is what is left in `dot_git` nothing but an `info/exclude` of Claude Code's runtime
    patterns, which it wrote only because it found the `.git`?"""
    info, exclude = dot_git / "info", dot_git / "info" / "exclude"
    if {p.name for p in dot_git.iterdir()} - {"info"}:
        return False
    if hostos.exists(info) and {p.name for p in info.iterdir()} - {"exclude"}:
        return False
    lines = exclude.read_text(encoding="utf-8", errors="replace").splitlines() \
        if hostos.exists(exclude) else []
    return all(_RUNTIME_EXCLUDE.match(line.strip()) for line in lines)


# What Claude Code writes into a `.git/info/exclude` it finds, and nothing else: its runtime
# files, under a comment naming it.
_RUNTIME_EXCLUDE = re.compile(r"^(?:#.*|\*\*/\.claude/\S*|\.claude/\S*)?$")


def _drop_our_state_from_a_git_dir_that_is_no_repository(ctx: GitContext) -> str:
    """This plugin's state in a `.git` above this clone that git does not read, taken away.

    Before #187 was fixed the common dir was worked out from the wrong directory, and state was
    written into `<home>/.git/claude-bestpractice`, making a `.git` where there had been none.
    From then on every folder under that home read as being in a repository: the gates placed a
    call from there in the folder itself and judged nothing, and Claude Code took the home for a
    repository and wrote its own `info/exclude` into it. Ours is removed; the `.git` with it
    only where what is left is that file, holding nothing but Claude Code's runtime patterns.
    """
    import shutil

    from .hookio import is_a_git_dir

    said = []
    for above in hostos.resolve(ctx.worktree_root).parents:
        dot_git = above / ".git"
        ours = dot_git / store.TIER_B_DIRNAME
        if not hostos.is_dir(dot_git) or is_a_git_dir(dot_git) or not hostos.is_dir(ours):
            continue
        shutil.rmtree(ours, ignore_errors=True)
        if _only_runtime_left(dot_git):
            (dot_git / "info" / "exclude").unlink(missing_ok=True)
            for empty in (dot_git / "info", dot_git):
                if hostos.exists(empty):
                    empty.rmdir()
            said.append(f"{dot_git}, which git does not read as a repository, removed")
        else:
            said.append(f"this plugin's state taken out of {dot_git}, which git does not read "
                        "as a repository; the rest of it is not ours and was left")
    return "; ".join(said)


# What `redact.strip_control` dropped from a cp1251 reading of Cyrillic: the second byte of
# a capital Р (D0 A0, read as a no-break space) and of a capital Э (D0 AD, a soft hyphen).
_LOST_AFTER_D0 = {"Р": 0xA0, "Э": 0xAD}
_CONSONANTS = set("бвгджзйклмнпрстфхцчшщ")
_ESCAPED = range(0xDC80, 0xDD00)


def _second_byte_lost_after_d0(raw: bytes, at: int) -> int:
    """The byte `strip_control` took from the D0 at `at`: Э before a small consonant, as in
    «Это», «Эх», «Экран»; Р everywhere else, as in «Релиз», «РФ», «ПРИВЕТ»."""
    following = raw[at + 1:at + 3].decode("utf-8", "replace")[:1]
    return _LOST_AFTER_D0["Э" if following in _CONSONANTS else "Р"]


def _with_lost_second_bytes(raw: bytes) -> tuple[bytes, int]:
    """`raw` with each D0 that `strip_control` left alone given its second byte back, and how
    many were guessed. A D0 at the very end is a cut, and the cut is left for the decoder."""
    mended = bytearray()
    guessed = 0
    for at, byte in enumerate(raw):
        mended.append(byte)
        if byte == 0xD0 and at + 1 < len(raw) and not 0x80 <= raw[at + 1] <= 0xBF:
            mended.append(_second_byte_lost_after_d0(raw, at))
            guessed += 1
    return bytes(mended), guessed


def _decodes_nearly_whole(read: str, unproven: int) -> bool:
    """At least one character decoded, and at most one in five of them unproven: a byte left
    as it was, a second byte guessed, a cut dropped. Counting the last two is what keeps a
    right «Deploy to РФ» as written: its Р took a guessed byte and its Ф was dropped as a cut,
    and with neither counted it read as one decoded character and nothing kept."""
    kept = sum(1 for ch in read if ord(ch) in _ESCAPED) + unproven
    decoded = sum(1 for ch in read if ord(ch) > 0x7F and ord(ch) not in _ESCAPED)
    return bool(decoded) and kept * 4 <= decoded


def _unescaped(read: str, page: str) -> str:
    """Each byte UTF-8 did not take, as the character `page` reads it."""
    return "".join(bytes([ord(ch) - 0xDC00]).decode(page) if ord(ch) in _ESCAPED else ch
                   for ch in read)


def _read_back_as_utf8(text: str, page: str) -> str:
    """`text` as it was before a reader decoded its UTF-8 bytes with `page`, or `text` itself
    where it is no such reading.

    Read run by run, never whole, since what was stored is not a bare reading: the plugin
    wrote its own words right beside it (the `…` of `drafts.TRUNCATED` is cp1251 byte 0x85,
    which no UTF-8 takes there), and `strip_control` dropped the half of a capital Р or Э
    that cp1251 shows as unprintable. A byte no UTF-8 takes stays the character it was; a D0
    with its second byte gone gets one back. Russian written right is told from a reading by
    count: its cp1251 bytes are almost never UTF-8, while a reading decodes nearly whole, so
    it is taken only where at most one byte in five stays as it was. A statement or title cut
    inside a character loses that half, before `drafts.TRUNCATED` where the plugin added it.
    """
    import codecs

    from .drafts import TRUNCATED

    if text.isascii():
        return text
    head, marker = (text[:-len(TRUNCATED)], TRUNCATED) if text.endswith(TRUNCATED) else (text, "")
    try:
        raw = head.encode(page)
    except UnicodeError:
        return text
    guessed = 0
    if page.replace("-", "").lower() in ("cp1251", "windows1251"):
        raw, guessed = _with_lost_second_bytes(raw)
    decoder = codecs.getincrementaldecoder("utf-8")("surrogateescape")
    read = decoder.decode(raw, final=False)
    cut = len(decoder.getstate()[0])
    if not _decodes_nearly_whole(read, guessed + cut):
        return text
    return _unescaped(read, page) + marker


def _ansi_code_page() -> str:
    """The code page an older version's streams spoke, which is the locale's own.

    Not `locale.getpreferredencoding`: in UTF-8 mode (`PYTHONUTF8=1`, and the default from
    Python 3.15, which the `.cmd` shims' `py -3` picks once installed) it answers utf-8 on
    any machine, and the repair would mark itself done having read nothing.
    """
    import locale

    getencoding = getattr(locale, "getencoding", None)  # 3.11+
    kernel = hostos.kernel32() if hostos.windows() else None
    if kernel is None:
        return getencoding() if getencoding else locale.getpreferredencoding(False)
    return f"cp{kernel.GetACP()}"


def _mend_words_read_in_the_locales_code_page(ctx: GitContext) -> str:
    """The founder's words an older version read through the locale's code page, put back.

    Until the package spoke UTF-8 on its own streams (`_speak_utf8`), every hook decoded what
    Claude Code sent it with the locale's code page where that was not UTF-8. On a Russian
    Windows «продолжи всё» was kept as «РїСЂРѕРґРѕР»Р¶Рё РІСЃС‘»: in each session's task statement,
    and in the title of each card a message opened. Text that encodes back into that code page
    and then decodes as UTF-8 is such a reading; Russian written right does neither, since its
    cp1251 bytes are no UTF-8. A title cut inside a character loses that half.
    """
    import codecs

    from . import plan, sessions

    page = _ansi_code_page()
    try:
        if codecs.lookup(page).name == "utf-8":
            return ""
    except LookupError:
        return ""
    statements = 0
    for rec in sessions.load_all(ctx):
        fixed = _read_back_as_utf8(rec.task_statement, page)
        if fixed != rec.task_statement:
            sessions.amend(ctx, rec.session_id, task_statement=fixed)
            statements += 1
    titles = 0
    for task in plan.load_all(ctx):
        fixed = _read_back_as_utf8(task.title, page)
        if fixed != task.title and plan.amend(ctx, task.id, title=fixed)[0] is not None:
            titles += 1
    if not statements and not titles:
        return ""
    return (f"{statements} task statement(s) and {titles} card title(s) read in the {page} code "
            "page put back as the founder wrote them")


def _keep_what_running_chats_were_told(ctx: GitContext) -> str:
    """The founder's words of each chat that was running when they began to be kept.

    Its agents would be told nothing of the ask until the founder spoke again; the session
    record's task statement is what of it there is (decision 0119).
    """
    from . import verbatim

    started = verbatim.keep_what_a_running_chat_was_told(ctx)
    return f"kept the task statement of {started} running chat(s) as its words" if started else ""
def _stamp_the_diff_each_merge_word_named(ctx: GitContext) -> str:
    """Each open pull request a `+merge` named before the word kept its diff, given the diff it
    had at the commit the word named (decision 0120): without it a code change pushed after the
    word would merge on it, as every merge did before. Revision 2 stamps again the ids read with
    three lines of context, which a clean rebase beside a hunk changed."""
    from . import pullrequest

    stamped = pullrequest.stamp_the_accepted_diffs(ctx)
    return f"{stamped} pull request(s) given the diff the founder's word was said about" \
        if stamped else ""


def _restamp_freezes_by_their_grammar(ctx: GitContext) -> str:
    """Freezes recorded before a runner's config was read by its file's grammar (card 0044).

    Their section stamps hash the lines a prefix reader kept, which `freeze.section_hash` no longer
    makes, so a standing freeze over a `pyproject.toml`, `setup.cfg` or `tox.ini` read as moved
    and the Stop gate refused its tree's every run. A stamp the old reader still agrees with is
    stamped again by the new one; one it does not agree with was moved before the upgrade, and
    stays moved. A `vite.config.*`, a runner's file from now on, is frozen as it stands: whether
    it changed since the freeze cannot be known.
    """
    restamped = 0
    for path, record, tree in _standing_freezes(ctx):
        fresh = _stamped_by_grammar(tree, record)
        if fresh != record:
            store.write_json(path, fresh)
            restamped += 1
    return f"re-stamped {restamped} test freeze(s) by their config files' grammar" if restamped else ""


def _standing_freezes(ctx: GitContext):
    """(file, record, tree) of each freeze not lifted whose tree is still there."""
    from . import freeze
    from .gitctx import GitError, resolve

    for path in freeze.kept_files(ctx):
        record = store.read_json(path, default=None)
        if not isinstance(record, dict) or record.get("lifted") or not record.get("worktree"):
            continue
        try:
            tree = resolve(str(record["worktree"]))
        except GitError:
            continue
        yield path, record, tree


def _take_tests_out_of_a_freezes_product(ctx: GitContext) -> str:
    """Freezes recorded before one classifier said what a test is (card 0047, decision 0140).

    Their `product` snapshot (decision 0126) holds a changed file only the runners' rules call a
    test (`app/tests.py`, `src/FooTest.java`, `spec/models/user_spec.rb`) as product code, which
    the freeze now leaves out: the snapshot never matched again, and the card's tests could not be
    amended without `+refreeze`. Each such file is taken out of it; every other entry stands, so a
    product file changed since the freeze still ends the amending.
    """
    from . import freeze

    mended = 0
    for path, record, tree in _standing_freezes(ctx):
        then = record.get("product")
        if not isinstance(then, dict):
            continue
        product = {rel: blob for rel, blob in then.items() if not freeze._test_side(tree, rel)}
        if product != then:
            store.write_json(path, {**record, "product": product})
            mended += 1
    return f"took tests out of {mended} test freeze(s)' product snapshot" if mended else ""


def _a_freeze_per_card(ctx: GitContext) -> str:
    """Freezes kept one per tree, `freezes/<tree>.json`, before a freeze was kept per tree and card
    (#438, #445): nothing reads that name now, so each is moved to its card's, lifted ones too,
    for `freeze._lifted_for` reads the founder's word given for that card. Where the card's file
    is already there it is the newer, and the old one goes. A session still on the old code reads
    only the old name, and sees no freeze until it upgrades; what it freezes there afterwards is
    read by this code too (`freeze._tree_file`)."""
    from . import freeze

    moved = 0
    for path in freeze.kept_files(ctx):
        record = store.read_json(path, default=None) if re.fullmatch(r"[0-9a-f]{12}", path.stem) \
            else None
        card = str(record.get("card") or "") if isinstance(record, dict) else ""
        if not card:
            continue
        target = path.with_name(freeze.file_name(path.stem, card))
        if hostos.exists(target):
            hostos.unlink(path)
        else:
            hostos.replace(path, target)
        moved += 1
    return f"kept {moved} test freeze(s) by their tree and card" if moved else ""


def _let_go_of_helpers_no_frozen_test_reaches(ctx: GitContext) -> str:
    """Freezes made before 2.27.2 held every helper in a test directory changed since the
    baseline, another planner's and a closed card's among them, and refused writes to those as
    frozen for their card until it closed (#455). Each standing freeze lets go of what its
    acceptance tests do not reach now (`freeze._frozen_set`); it gains nothing, so nothing the
    implementer may have changed is stamped. A freeze with any held file moved is left as it
    stands: what its tests reach cannot be read off files that are no longer what was frozen."""
    from . import freeze

    narrowed = 0
    for path, record, tree in _standing_freezes(ctx):
        held = record.get("paths")
        acceptance = record.get("acceptance")
        if not isinstance(held, dict) or not isinstance(acceptance, list) or not acceptance \
                or freeze.blob_hashes(tree, list(held)) != held:
            continue
        keep = set(freeze._frozen_set(tree, [str(rel) for rel in acceptance], freeze._listed(tree)))
        paths = {rel: blob for rel, blob in held.items() if rel in keep}
        if paths != held:
            store.write_json(path, {**record, "paths": paths})
            narrowed += 1
    return (f"let go of the helpers no frozen test reaches in {narrowed} test freeze(s)"
            if narrowed else "")


# The switches of refusals decision 0144 deleted, and the state they kept: the drift the Stop gate
# had given up on, by session.
_RETIRED_KEYS = ("compare_dependencies", "scope_drift_block")
_SETTLED_DRIFT = "settled-drift.json"
# The review findings the founder ruled false, read only by a merge that no longer lists them.
_DISMISSED = "review-dismissed.json"


def _clear_what_the_stop_refusals_left(ctx: GitContext) -> str:
    """The Stop gate's dependency, drift and no-card refusals are gone, and a merge lists no
    review finding (decision 0144).

    Their switches in the founder's `config.json` would be named "unknown key" at every session
    start, and a word of theirs recorded for one would wait for a `set` that no longer accepts
    it; both go, every other key kept as they wrote it. The drift the gate had let go of (Tier B)
    and the findings ruled false (`claude-bp dismiss`, Tier A) have no reader.
    """
    from . import config

    done = []
    dropped = _drop_config_keys(ctx, _RETIRED_KEYS)
    if dropped:
        done.append(f"dropped {', '.join(dropped)} from {config.CONFIG_NAME}")
    for key in _RETIRED_KEYS:
        if config.asked_for(ctx, key) is not None:
            config.clear_switch(ctx, key)
            done.append(f"forgot the word for {key}")
    drift = store.tier_b(ctx, _SETTLED_DRIFT)
    if hostos.is_file(drift):
        drift.unlink()
        done.append(f"removed {drift.name}")
    if drop_untracked(ctx.worktree_root, [store.tier_a(ctx, _DISMISSED)]):
        done.append(f"removed {_DISMISSED}")
    return "; ".join(done)


_VITE_CONFIG = re.compile(r"^vite\.config\.[cm]?[jt]s$")


def _stamped_by_grammar(tree: GitContext, record: dict) -> dict:
    """`record` with each section stamp the old reader still agrees with made by the new one, and
    each `vite.config.*` of `tree` frozen by its bytes now."""
    from . import freeze

    sections = dict(record.get("sections") or {})
    for rel, stamp in sections.items():
        try:
            text = (tree.worktree_root / rel).read_text(encoding="utf-8", errors="surrogateescape")
        except OSError:
            continue
        if _stamp_before_0044(rel, text) == stamp:
            sections[rel] = freeze.section_hash(rel, text)
    paths = dict(record.get("paths") or {})
    vite = [rel for rel in freeze._listed(tree)
            if _VITE_CONFIG.match(PurePosixPath(rel).name) and rel not in paths]
    paths.update(freeze.blob_hashes(tree, vite, write=True))
    return {**record, "sections": sections, "paths": paths}


# The section headers the reader before card 0044 kept lines under, by line prefix.
_PREFIXES_BEFORE_0044 = {"pyproject.toml": "[tool.pytest", "setup.cfg": "[tool:pytest]",
                         "tox.ini": "[pytest]"}
_HEADER_BEFORE_0044 = re.compile(r"^\s*\[\[?[^\[\]=\"']+\]\]?\s*(?:#.*)?$")


def _stamp_before_0044(rel: str, text: str) -> str:
    """A section's stamp as `freeze.section_hash` made it before card 0044. Only here, to tell
    whether a stamp it made still holds: `package.json` was read as JSON then as now, and a file
    that was not JSON stamped "unreadable"."""
    prefix = _PREFIXES_BEFORE_0044.get(PurePosixPath(rel).name)
    if prefix is None:
        from . import freeze

        try:
            json.loads(text)
        except ValueError:
            return "unreadable"
        return freeze.section_hash(rel, text)
    kept: list[str] = []
    inside = False
    for line in text.splitlines():
        if _HEADER_BEFORE_0044.match(line):
            inside = line.strip().startswith(prefix)
        if inside and line.strip():
            kept.append(line.rstrip())
    return hashlib.sha1("\n".join(kept).encode("utf-8", "surrogateescape")).hexdigest()


# What decision 0143 cut left behind: the files only the stage probe, the skill check, the fuse and
# the auto-mode notice read, the config keys only the stage and the clean re-run read, the ratchet's
# markers and the cards the skill check filed. Nothing reads any of them now.
_CUT_TIER_B = ("stage-signals.json", "skill-findings.json", "skill-notices.json", "fuse.json",
               "auto-mode-denials.json")
_CUT_CONFIG_KEYS = ("stage_override", "clean_rerun")
_CUT_STAGE_DIR = "stage"
_CUT_CARDS_FROM = "skillcheck"


def _take_out_what_the_cut_features_left(ctx: GitContext) -> str:
    """The state of the stage, the skill check, the fuse and the auto-mode notice, taken out.

    Tier B by name; the stage markers git does not track from every tree (`drop_untracked`); the
    two config keys from the copy every tree reads; the
    skill check's unclaimed cards to `withdrawn/`.
    """
    from . import plan

    files = [path for path in (store.tier_b(ctx, name) for name in _CUT_TIER_B) if hostos.is_file(path)]
    for path in files:
        path.unlink()
    markers = sum(drop_untracked(root, [root / store.TIER_A_DIRNAME / _CUT_STAGE_DIR])
                  for root in _trees_of(ctx))
    keys = _drop_config_keys(ctx, _CUT_CONFIG_KEYS)
    taken = plan.withdraw_filed(ctx, _CUT_CARDS_FROM, lambda _card: True)
    said = [f"{len(files)} file(s) of features cut by decision 0143 removed" if files else "",
            f"{markers} stage marker(s) removed" if markers else "",
            f"{', '.join(keys)} dropped from the config: nothing reads them" if keys else "",
            f"{len(taken)} card(s) the skill check filed withdrawn" if taken else ""]
    return "; ".join(part for part in said if part)


def _drop_config_keys(ctx: GitContext, retired: tuple[str, ...]) -> list[str]:
    """The keys of `retired` the founder's `config.json` held, taken out of it, every other key
    kept as they wrote it. One that does not parse is left alone."""
    from . import config

    path = config.config_path(ctx)
    raw = store.read_json(path, default=None)
    keys = [key for key in retired if isinstance(raw, dict) and key in raw]
    if keys:
        store.write_json(path, {key: value for key, value in raw.items() if key not in keys}, mode=0o644)
    return keys


def _let_go_of_the_cut_gates(ctx: GitContext) -> str:
    """What the gates decision 0145 deleted left behind: each loop's record of the scoped rules it
    had loaded (`rules-in-context/`), which nothing reads now, and their switches in the main
    checkout's `config.json`, which every session start named as unknown keys."""
    import shutil

    said = []
    loaded = store.tier_b(ctx, "rules-in-context")
    if hostos.is_dir(loaded):
        shutil.rmtree(loaded, ignore_errors=True)
        said.append("dropped the record of which scoped rules each loop had loaded")
    cut = _drop_config_keys(ctx, _CUT_KEYS)
    if cut:
        said.append(f"took {', '.join(cut)} out of config.json: their gates are gone")
    return "; ".join(said)


def _take_harness_blocks_off_the_founders_words(ctx: GitContext) -> str:
    """What older versions stored as the founder's words with a block of the harness's in it.

    A block whose name was on no list, `<browser_instruction>` that Claude in Chrome and VS Code
    put before the founder's message, stayed in the task statement, the title of the card the
    message opened, the words kept for agents, and decision drafts (#441). Each goes through
    `founder.strip_envelopes` now, as the stored records they are (`stored=True`), so the founder's
    own XML stays: a statement is rewritten to what is left (nothing, where it
    was cut inside the block); a card a message opened is retitled, or withdrawn where nothing is
    left and nobody took it up or wrote on it, or else titled as the Stop gate titles a card
    with no statement; a kept message that was only the block goes; a draft made from a block
    goes (`drafts.nobodys_words`). Running it again finds nothing.
    """
    from . import drafts, verbatim

    said: list[str] = []
    statements = _strip_statements(ctx)
    if statements:
        said.append(f"took the harness's blocks off {statements} task statement(s)")
    withdrawn, retitled = _retitle_cards_a_block_titled(ctx)
    if withdrawn or retitled:
        said.append(f"withdrew {withdrawn} and retitled {retitled} card(s) a harness block "
                    "had titled")
    folder = store.tier_b(ctx, verbatim.DIRNAME)
    kept = sum(_strip_kept_words(path) for path in sorted(folder.glob("*.jsonl"))) \
        if hostos.is_dir(folder) else 0
    if kept:
        said.append(f"took the harness's blocks off the founder's kept words of {kept} chat(s)")
    dropped = drafts.drop_what_nobody_typed(ctx)
    if dropped:
        said.append(f"dropped {dropped} decision draft(s) made from a harness block")
    return "; ".join(said)


def _strip_statements(ctx: GitContext) -> int:
    """Each session's task statement through `founder.strip_envelopes`; how many changed."""
    from . import founder, sessions

    changed = 0
    for record in sessions.load_all(ctx):
        typed = founder.strip_envelopes(record.task_statement, stored=True)
        if typed != record.task_statement.strip():
            sessions.amend(ctx, record.session_id, task_statement=typed)
            changed += 1
    return changed


def _retitle_cards_a_block_titled(ctx: GitContext) -> tuple[int, int]:
    """(withdrawn, retitled) of the cards a founder's message opened with a harness block in
    the title. Only those: a title a session wrote, `<config> parser` say, is its own."""
    from . import founder, plan

    def nothing_left(card) -> bool:
        return not founder.strip_envelopes(card.title, stored=True) and plan._untouched(card)

    withdrawn = plan.withdraw_filed(ctx, plan.FROM_THE_FOUNDER, nothing_left)
    retitled = 0
    for card in plan.load_all(ctx):
        typed = founder.strip_envelopes(card.title, stored=True).splitlines()
        title = (typed[0] if typed else f"work on {card.branch or 'this branch'}")
        if card.source == plan.FROM_THE_FOUNDER and title[:plan.MAX_TITLE_CHARS] != card.title:
            plan.amend(ctx, card.id, title=title[:plan.MAX_TITLE_CHARS])
            retitled += 1
    return len(withdrawn), retitled


def _strip_kept_words(path: Path) -> int:
    """One chat's kept words through `founder.strip_envelopes`, a message of nothing else
    dropped. 1 where the record changed."""
    from . import founder

    rows = store.read_jsonl(path)
    clean = []
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("text"), str):
            typed = founder.strip_envelopes(row["text"], stored=True)
            if not typed:
                continue
            row = {**row, "text": typed} if typed != row["text"].strip() else row
        clean.append(row)
    if clean == rows:
        return 0
    store.rewrite_jsonl(path, clean)
    return 1


# The switches of the gates decision 0145 deleted.
_CUT_KEYS = ("rules_in_context", "route_search", "commit_conventions", "max_repeat_signature",
             "subagent_fanout", "research_fanout")


def _move_decisions_out_of_the_rules(ctx: GitContext) -> str:
    """Decision records tracked in `.claude/rules/decisions/`, moved with `git mv` into
    `.claude/decisions/` in this session's own tree (card 0101).

    Claude Code loads what is under `.claude/rules/` beside every file its `paths:` names, so
    whoever read a file took in every record about it: 55 records, ~33k tokens, on one read of
    `plugin/bin/pre-tool`. Staged, never committed: the session ships the move in its next pull
    request. This tree's index and no other (#254). Done for the clone only once the trunk holds
    none there: until then each tree moves its own (#464 review). A record whose name the new
    directory already holds stays where it is, read from there all the same.
    """
    from . import knowledge

    root = ctx.worktree_root
    listed = _git_here(root, ["ls-files", "-z", "--", knowledge.DECISIONS_UNDER_RULES])
    if listed.returncode != 0:
        raise Unfinished("")
    tracked = [name for name in listed.stdout.split("\0") if name]
    held = _the_trunk_holds_them(ctx)
    if not tracked:
        if held:
            raise Unfinished("")
        return ""
    if _the_move_waits(ctx):
        raise Unfinished("")
    moved = _git_mv_records(root, tracked)
    _drop_emptied(root / knowledge.DECISIONS_UNDER_RULES)
    index = root / knowledge.RULES_DIR / knowledge.INDEX
    if moved and hostos.is_file(index):
        index.write_text(knowledge.build_index(ctx), encoding="utf-8")
    if held:
        raise Unfinished(_moved_note(moved))
    return _moved_note(moved)


def _the_trunk_holds_them(ctx: GitContext) -> bool:
    """Whether the trunk still tracks records under the rules: a tree cut from it brings them
    back, so the repair is not done for the clone. True where git cannot say."""
    from . import knowledge
    from .gitctx import trunk

    ref = trunk(ctx).ref
    if not ref:
        return False
    found = _git_here(ctx.worktree_root, ["ls-tree", "-d", "--name-only", ref, "--",
                                          knowledge.DECISIONS_UNDER_RULES])
    return found.returncode != 0 or bool(found.stdout.strip())


# What a tree's git dir holds while a rebase, a merge, a cherry-pick or a revert waits for its
# commit, which would carry a move staged now.
_UNDER_WAY = ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD")


def _the_move_waits(ctx: GitContext) -> bool:
    """Whether a move staged in this tree now would ship where it must not: in a commit a
    rebase, merge, cherry-pick or revert under way here makes, or in the main checkout, where
    nobody commits under the worktree rule and staged renames keep it from coming level with
    the trunk, and where another live session's next commit would carry it."""
    from . import config, sessions, worktree

    found = _git_here(ctx.worktree_root, ["rev-parse", "--absolute-git-dir"])
    git_dir = Path(found.stdout.strip())
    if found.returncode != 0 or any(hostos.exists(git_dir / name) for name in _UNDER_WAY):
        return True
    here = hostos.resolve(ctx.worktree_root)
    if here != hostos.resolve(worktree.main_checkout(ctx)):
        return False
    if config.load(ctx).require_worktree:
        return True
    mine, _trust = sessions.resolve_owner()
    return any(rec.pid != mine and hostos.resolve(Path(rec.worktree)) == here
               for rec in sessions.live_sessions(ctx))


def _drop_emptied(old: Path) -> None:
    """`git mv` leaves the emptied directory behind; one with anything untracked in it stays."""
    for left in sorted([old, *(path for path in old.rglob("*") if hostos.is_dir(path))],
                       key=lambda path: -len(path.parts)):
        with contextlib.suppress(OSError):
            left.rmdir()


def _git_mv_records(root: Path, tracked: list[str]) -> int:
    """`git mv` each of `tracked` from under the rules into the decisions directory, by the
    directory it goes into; one whose name is there already stays. How many moved."""
    from . import knowledge

    groups: dict[str, list[str]] = {}
    for name in tracked:
        target = Path(knowledge.DECISIONS_DIR) / Path(name).relative_to(knowledge.DECISIONS_UNDER_RULES)
        if not hostos.exists(root / target):
            groups.setdefault(target.parent.as_posix(), []).append(name)
    moved = 0
    for into, names in groups.items():
        (root / into).mkdir(parents=True, exist_ok=True)
        if _git_here(root, ["mv", "--", *names, f"{into}/"]).returncode != 0:
            raise Unfinished(_moved_note(moved))
        moved += len(names)
    return moved


def _moved_note(moved: int) -> str:
    return (f"{moved} decision record(s) moved with `git mv` out of `.claude/rules/decisions/` "
            "into `.claude/decisions/`, staged for this tree's next pull request" if moved else "")


def _git_here(root: Path, args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(root), capture_output=True,
                          encoding="utf-8", errors="surrogateescape", timeout=120)


def _reviews_name_their_diff(ctx: GitContext) -> str:
    """Card 0102: a review counts by the diff its verdict names. Each `reviews/<branch>.json` loses
    its list of started diffs and the starts kept by agent id, which nothing reads now. Its verdict
    rows stay: they name no diff, so a clean one counts for no merge and a blocking one still holds.
    A branch whose merge needs a review is told so by the merge gate, and one more round of the
    same reviewer, whose verdict names the diff, lets it through."""
    from . import mergecheck

    folder = store.tier_b(ctx, mergecheck.REVIEWS_DIR)
    changed = sum(_old_starts_dropped(path)
                  for path in (sorted(folder.glob("*.json")) if hostos.is_dir(folder) else []))
    return (f"{changed} branch(es) reviewed before card 0102: a verdict now counts only where it "
            "names the diff it read, so a merge that needs a review asks for one more round of "
            "the same reviewer") if changed else ""


def _old_starts_dropped(path: Path) -> bool:
    """Drop from one reviews file the started-diff list and the starts kept by agent id. Whether
    it changed."""
    from . import mergecheck

    try:
        with store.guarded_json(path, default={}) as box:
            held = box[0] if isinstance(box[0], dict) else {}
            started = mergecheck._kept(held, mergecheck.STARTED)
            kept = {patch: row for patch, row in started.items() if row.get("branch")}
            if "patches" not in held and kept == started:
                return False
            box[0] = {**{k: v for k, v in held.items() if k != "patches"}, mergecheck.STARTED: kept}
            return True
    except (store.LockTimeout, OSError) as exc:
        raise Unfinished("") from exc


# What the commit review kept (card 0105, E2): its reports in each tree's Tier A, and the findings
# it had raised already, in Tier B. Its findings on the board are closed: nothing refreshes them.
_COMMIT_REVIEW_REPORTS = "reviews"
_COMMIT_REVIEW_RAISED = "review-raised.json"


def _let_go_of_the_commit_review(ctx: GitContext) -> str:
    """Card 0105 (E2): `review-commit` is gone. Its reports git does not track (`drop_untracked`),
    the findings it had raised, and its open items on the board go with it."""
    removed = sum(1 for tree in _trees_of(ctx)
                  if drop_untracked(tree, [tree / store.TIER_A_DIRNAME / _COMMIT_REVIEW_REPORTS]))
    raised = store.tier_b(ctx, _COMMIT_REVIEW_RAISED)
    if hostos.is_file(raised):
        raised.unlink()
    closed = _close_the_commit_reviews_findings(ctx)
    said = [f"{removed} tree(s)' commit review reports" if removed else "",
            f"{closed} commit review finding(s) on the board" if closed else ""]
    return ("the commit review is gone: removed " + " and ".join(s for s in said if s)) if any(said) else ""


def _close_the_commit_reviews_findings(ctx: GitContext) -> int:
    """Close the commit review's findings on the board. How many."""
    from . import board

    closed = [str(item["id"]) for item in board.open_items(ctx, with_provenance=False, limit=None)
              if str(item.get("id") or "").startswith("review-")
              and "review finding" in str(item.get("text") or "")]
    for item_id in closed:
        board.close_open_item(ctx, item_id)
    return len(closed)


# What the map handed to each subagent's task kept (card 0105, D6), in Tier B.
_TASK_MAP_CACHES = ("repomap-facts.json", "repomap-cache.json")


def _let_go_of_the_task_map(ctx: GitContext) -> str:
    """Card 0105 (D6): the map of a subagent's task is gone, and its caches with it, ~1 MB of
    Tier B on this repository."""
    gone = [name for name in _TASK_MAP_CACHES if hostos.is_file(store.tier_b(ctx, name))]
    for name in gone:
        store.tier_b(ctx, name).unlink()
    return f"removed the task map's cache ({', '.join(gone)})" if gone else ""


_REPAIRS = {
    "0001-task-paths": (1, _backfill_task_paths),
    "0002-quarantine-unreadable": (1, _quarantine_unreadable_state),
    "0003-absorb-scratch-todos": (1, _absorb_scratch_todos),
    "0004-lift-the-tool-call-ceiling": (2, _lift_the_tool_call_ceiling),
    "0005-trees-into-the-no-prompt-zone": (3, _move_trees_into_the_no_prompt_zone),
    "0006-drop-the-witness-timeout": (2, _drop_the_witness_timeout),
    "0007-forget-a-switch-taken-as-a-task": (1, _forget_a_statement_that_was_only_a_switch),
    "0008-collapse-the-decision-inbox": (2, _collapse_the_decision_inbox),
    "0009-drop-defects-that-are-not-ours": (1, _drop_defects_from_things_that_are_not_gates),
    "0010-shrink-unverified-reasons": (1, _shrink_unverified_reasons),
    "0011-close-shipped-cards": (1, _close_cards_whose_work_shipped),
    "0012-carry-worktree-tasks-home": (1, _carry_this_worktrees_tasks_home),
    "0013-restage-ledger-moves": (1, _restage_ledger_moves_git_lost),
    "0014-reconcile-ledger-copies": (1, _reconcile_scattered_ledger_copies),
    "0015-untrack-the-ledger": (2, _untrack_the_ledger),
    "0016-drop-the-compaction-marker": (1, _drop_the_compaction_demand_marker),
    "0017-finish-removals-done-by-hand": (1, _finish_removals_done_by_hand),
    "0018-put-back-what-reindex-stranded": (1, _put_back_what_a_reindex_stranded),
    "0019-put-back-a-config-set-aside": (1, _put_back_a_config_set_aside),
    "0020-push-gate-out-of-shared-hooks": (1, _take_the_push_gate_out_of_shared_hooks),
    "0021-drop-the-hook-under-a-literal-tilde": (1, _drop_the_hook_under_a_literal_tilde),
    "0022-unchain-a-hook-that-calls-itself": (1, _unchain_a_hook_that_calls_itself),
    "0023-drop-an-empty-quarantine-block": (1, _drop_an_empty_quarantine_block),
    "0024-forget-a-number-carried-to-the-next-pull-request":
        (1, _forget_numbers_carried_to_the_next_pull_request),
    "0025-carry-checkpoints-out-of-trees": (1, _carry_checkpoints_out_of_trees),
    "0026-forget-a-red-suite-that-never-ran": (1, _forget_a_red_suite_that_never_ran),
    # Revision 3 of 0027 and 0030, 2 of 0062: run again with the known formats vendored from
    # gitleaks (decision 0142), which take keys the old list of ten formats let through:
    # `glpat-`, `npm_`, `hf_`, `dop_v1_`, `SG.`, `xoxe-`, a webhook URL and the rest.
    "0027-scrub-what-a-failing-suite-printed": (3, _scrub_what_a_failing_suite_printed),
    "0028-drop-the-shared-verification-token": (1, _drop_the_shared_verification_token),
    "0029-unstamp-greens-a-changed-tracked-file-could-hide":
        (1, _unstamp_greens_a_changed_tracked_file_could_hide),
    "0030-scrub-captured-secrets": (3, _scrub_what_was_captured_with_a_secret_in_it),
    "0031-quote-the-status-line": (1, _quote_the_status_line),
    "0032-restore-cards-a-pull-took": (1, _restore_cards_a_pull_took),
    "0033-let-a-run-as-configured-clear-a-red-suite": (1, _let_a_run_as_configured_clear_a_red_suite),
    "0034-take-the-goal-command-off-a-statement": (1, _take_the_goal_command_off_a_statement),
    "0035-close-no-pull-request-items-a-pull-request-answered":
        (1, _close_no_pull_request_items_a_pull_request_answered),
    "0036-forget-a-number-another-tree-opened": (1, _forget_a_number_another_tree_opened),
    "0037-begin-the-log-of-the-founders-words": (1, _begin_the_log_of_the_founders_words),
    "0038-unstage-what-another-tree-staged": (1, _unstage_what_another_tree_staged),
    "0039-withdraw-messages-that-were-never-work": (1, _withdraw_messages_that_were_never_work),
    "0040-name-who-paused-a-card": (1, _name_who_paused_a_card),
    "0041-forget-a-red-suite-the-pytest-guard-left": (1, _forget_a_red_suite_the_pytest_guard_left),
    "0042-let-go-of-what-dead-runs-and-sessions-left": (1, _let_go_of_what_dead_runs_left),
    "0043-cut-the-logs-down-to-what-is-live": (1, _cut_the_logs_down_to_what_is_live),
    "0044-forget-a-red-suite-of-lost-connections": (2, _forget_a_red_suite_of_lost_connections),
    "0045-drop-drafts-nobody-typed": (1, _drop_drafts_nobody_typed),
    "0046-carry-attempts-out-of-trees": (1, _carry_attempts_out_of_trees),
    "0047-clear-blockers-off-cards-not-paused": (1, _clear_blockers_off_cards_not_paused),
    "0048-judge-open-pull-requests-again": (1, _refresh_what_pull_requests_are_blocked_by),
    "0049-a-branch-gone-closes-no-pull-request": (1, _mark_pull_requests_closed_by_a_branch_gone),
    "0050-hand-a-resumed-chat-the-records-it-wrote":
        (1, _hand_a_resumed_chat_the_records_it_wrote),
    "0051-carry-cards-only-a-tree-holds": (1, _carry_cards_only_a_tree_holds),
    "0052-drop-our-state-from-a-git-dir-that-is-no-repository":
        (1, _drop_our_state_from_a_git_dir_that_is_no_repository),
    "0054-mend-words-read-in-the-wrong-code-page": (1, _mend_words_read_in_the_locales_code_page),
    # 0054 read a statement whole and missed what the plugin stored beside the reading; it
    # marked itself done there all the same, so the run-by-run reading needs its own key.
    "0055-mend-the-words-0054-left-wrong": (1, _mend_words_read_in_the_locales_code_page),
    "0056-keep-what-running-chats-were-told": (1, _keep_what_running_chats_were_told),
    "0057-stamp-the-diff-each-merge-word-named": (2, _stamp_the_diff_each_merge_word_named),
    "0058-close-settled-hand-offs": (1, _close_hand_offs_a_settled_pull_request_left),
    "0059-forget-switches-a-second-reader-recorded": (1, _forget_switches_a_second_reader_recorded),
    "0060-restamp-freezes-by-their-grammar": (1, _restamp_freezes_by_their_grammar),
    "0062-scrub-the-founders-kept-words-again": (2, _scrub_the_founders_kept_words),
    "0063-take-tests-out-of-a-freezes-product": (1, _take_tests_out_of_a_freezes_product),
    "0064-take-out-what-the-cut-features-left": (1, _take_out_what_the_cut_features_left),
    "0065-clear-what-the-stop-refusals-left": (1, _clear_what_the_stop_refusals_left),
    "0066-let-go-of-the-cut-gates": (1, _let_go_of_the_cut_gates),
    "0067-a-freeze-per-card": (1, _a_freeze_per_card),
    "0068-take-harness-blocks-off-the-founders-words":
        (1, _take_harness_blocks_off_the_founders_words),
    "0069-let-go-of-helpers-no-frozen-test-reaches": (1, _let_go_of_helpers_no_frozen_test_reaches),
    "0070-move-decisions-out-of-the-rules": (1, _move_decisions_out_of_the_rules),
    "0071-reviews-name-their-diff": (1, _reviews_name_their_diff),
    "0072-let-go-of-the-commit-review": (1, _let_go_of_the_commit_review),
    "0073-let-go-of-the-task-map": (1, _let_go_of_the_task_map),
}


# Checkbox items, in every shape markdown writes them: `-`, `*`, `+`, or `1.` before the
# box. Filename patterns were the first version of this and they missed an entire real
# setup — `docs/TODO.md`, `docs/pre-release-todo.md`, `.claude/commands/todo.md` — because
# nobody agreed to the naming convention the plugin was quietly expecting. What a
# registry looks like INSIDE is not a convention; it is markdown.
_OPEN_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[ \]\s+(?P<text>\S.*?)\s*$", re.M)
_DONE_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[[xX]\]\s", re.M)

# A template's checkboxes are a FORM, ticked in the pull request body on GitHub and never
# in the file. So it can never leave the list: `.github/pull_request_template.md` sat at
# "3 open item(s)" permanently and surfaced on every run, with no migration able to change
# the count. Reported as issue #63.
#
# Unlike the two conventions this feature invented and had to retract, these paths are
# GitHub's own and documented — every location it will read a template from, in the
# spellings it accepts. Not a guess about how somebody might name a file.
_TEMPLATE = re.compile(
    r"(?:^|/)(?:\.github/)?(?:"
    r"pull_request_template\.md|issue_template\.md|"
    r"PULL_REQUEST_TEMPLATE(?:/.+\.md|\.md)|ISSUE_TEMPLATE(?:/.+\.md|\.md)"
    r")$",
    re.I,
)

IGNORED = "adoption-ignored.json"

# Below this a document is prose that happens to contain a checkbox, not a registry.
MIN_ITEMS = 2


def open_items(text: str) -> list[str]:
    """The unfinished items a document is tracking."""
    return [m.group("text")[:plan_title_limit()] for m in _OPEN_ITEM.finditer(text)]


def _key(relative: str) -> str:
    """One spelling of a path, so `--ignore ./docs/x.md` and `--check docs/x.md` agree."""
    return PurePosixPath(relative.strip()).as_posix()


def _ignored(ctx: GitContext) -> dict:
    """Every document declared curated, from every checkout of this clone.

    Tier A lives inside the working tree, so this decision was per-worktree in a product
    whose premise is three to eight of them at once: `--ignore` in one tree, and every
    sibling went on counting the same document as untracked work forever (#98). It is the
    same fact and the same fix as `plan.load_all` — "this registry is ours" is true of the
    repository, so any checkout carrying the decision carries it for all of them.
    """
    merged: dict = {}
    for _path, record in _ignore_files(ctx):
        merged.update({_key(k): v for k, v in record.items() if isinstance(k, str)})
    return merged


def _ignore_files(ctx: GitContext) -> list[tuple[Path, dict]]:
    """Every checkout's ignore record, in the order a merge would apply them."""
    from .plan import sibling_worktrees

    out: list[tuple[Path, dict]] = []
    for root in sibling_worktrees(ctx) or [ctx.worktree_root]:
        path = root / store.TIER_A_DIRNAME / IGNORED
        record = store.read_json(path, default={})
        if isinstance(record, dict) and record:
            out.append((path, record))
    return out


def ignored_by(ctx: GitContext, relative: str) -> Path | None:
    """The file holding this decision, which is not always one this checkout has.

    "Delete that entry" is not an instruction a founder standing in a worktree can follow
    when the entry is in a sibling's copy and their own tree has no such file at all.
    """
    wanted = _key(relative)
    found = None
    for path, record in _ignore_files(ctx):
        if any(_key(k) == wanted for k in record if isinstance(k, str)):
            found = path
    return found


def is_ignored(ctx: GitContext, relative: str) -> bool:
    """Has the founder already said this document is theirs to keep?

    Read by every surface that would otherwise report it, because a decision one command
    honours and another contradicts is worse than no decision: `--ignore` said it would
    not be raised again and `--check` raised it in the next breath, with a non-zero exit
    a script could act on (#98).
    """
    return _key(relative) in _ignored(ctx)


def ignore(ctx: GitContext, relative: str, why: str = "curated by hand") -> None:
    """Declare a document none of the plugin's business, permanently.

    Without this the board nags about the same file every session forever, and a warning
    nothing can clear is one the founder learns to scroll past — which costs the warnings
    that matter. Tier A, because "this registry is ours, leave it alone" is a fact about
    the repository and should travel with it rather than be re-decided per clone.
    """
    record = store.read_json(store.tier_a(ctx, IGNORED), default={})
    if not isinstance(record, dict):
        record = {}
    # This checkout's own file, not the merged view: writing the union back would copy a
    # sibling's decisions onto this branch and commit them as if they had been made here.
    record[_key(relative)] = {
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "why": why
    }
    store.write_json(store.tier_a(ctx, IGNORED), record, mode=0o644)


def registries(ctx: GitContext) -> list[Path]:
    """Documents that are tracking work, found by what is in them.

    Everything the founder has not already said to leave alone, and not the ledger's own
    files. `.claude/` is skipped because a slash-command that happens to describe a TODO
    workflow is not a backlog.
    """
    root = ctx.worktree_root
    skip = _ignored(ctx)
    found: list[Path] = []
    for path in sorted(p for p in store.files_under(root, _SKIP) if p.name.endswith(".md")):
        relative = path.relative_to(root).as_posix()
        if _key(relative) in skip:
            continue
        if _TEMPLATE.search(relative):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if POINTER in text or len(open_items(text)) < MIN_ITEMS:
            continue
        found.append(path)
    return found


def _not_ours_to_judge(ctx: GitContext, relative: str) -> bool:
    """The ledger's own documents, a form rather than a backlog, and anything curated."""
    return (
        relative.startswith(store.TIER_A_DIRNAME)
        or bool(_TEMPLATE.search(relative))
        or any(part in _SKIP for part in Path(relative).parts)
        or is_ignored(ctx, relative)
    )


def second_ledger(ctx: GitContext, target: Path, text: str) -> str:
    """Is this write standing a task registry up beside the ledger? The refusal, or "".

    The registry check ran at SessionStart and nowhere else, so it could only ever report
    documents that already existed. A session that CREATED one mid-session was told
    nothing: the duplicate was written, wired into three entry points and committed across
    two commits before a merge conflict with another session's migration made it visible
    (#103). The founder had asked for a TODO system "while the plugin does not support it",
    and neither of them noticed that it does.

    Deliberately narrow, because a false refusal here costs the founder a document they
    meant to write:

    - only when the ledger already holds tasks — an empty ledger means this may be how
      this repository starts tracking work, and SessionStart already says so;
    - only when the file does not exist yet, so editing or MIGRATING a registry that is
      already there is never refused;
    - never the ledger's own files, whose task documents are full of checkboxes;
    - never a document already declared curated, which is the standing answer to this.
    """
    from . import plan

    if hostos.exists(target) or not any(plan.summary(ctx).values()):
        return ""
    try:
        relative = hostos.resolve(target).relative_to(hostos.resolve(ctx.worktree_root)).as_posix()
    except (OSError, ValueError):
        return ""
    if _not_ours_to_judge(ctx, relative):
        return ""
    items = open_items(text)
    if POINTER in text or len(items) < MIN_ITEMS:
        return ""

    counts = plan.summary(ctx)
    held = sum(counts.values())
    return (
        f"claude-bestpractice: {relative} is a second place to track work — it holds "
        f"{len(items)} open item(s), and the ledger already holds {held}.\n"
        "  Two registries in one repository is the state this plugin exists to prevent: "
        "the sessions that read one never see the other, and it surfaces as a merge "
        "conflict rather than as a question.\n"
        f"  Put them in the ledger:  claude-bp-plan add \"<title>\"  (or `park` when "
        "another session will pick it up).\n"
        f"  Or, if this document is yours to curate by hand and the ledger is not the "
        f"place for it:  claude-bp-plan adopt --ignore {relative}"
    )


def coverage(ctx: GitContext, path: Path) -> tuple[int, int]:
    """(items in the document, items already in the ledger from it).

    This is the whole reason migration can be delegated to the agent rather than asked
    of it. The plugin does not have to read the prose or judge the result — it counts
    what the document is tracking and counts what the ledger holds from that document,
    and the gap is a number. An agent that says it migrated a registry and left twenty
    items behind is contradicted by arithmetic, not by opinion.
    """
    from . import plan

    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0, 0
    relative = path.relative_to(ctx.worktree_root).as_posix()
    migrated = sum(1 for task in plan.load_all(ctx) if task.source == relative)
    return len(open_items(text)), migrated


# What this can and cannot see, stated once so every surface can say the same thing.
#
# Twice now a shape was invented and quietly expected of the founder: first the filename
# `TODO-<name>.md`, then a checkbox list. Both were wrong in the same way — a convention
# nobody agreed to, presented as detection. A registry keyed by id and status is exactly
# what this feature is for, and it matches neither.
#
# So detection is best-effort and SAYS SO. The failure that matters is not missing a
# document; it is announcing that nothing was missed.
RECOGNISED = "checkbox lists (`- [ ] …`)"

# Said wherever a list of findings is shown, and NOT only where the list is empty — which
# is where v1.3.1 said it, and is the path that matters least. A repository with no
# checkbox document at all is one where nobody is mid-task; the mixed repository is where
# the message is believed, because a one-item list reads as a result rather than as an
# absence. That reading is what produced the field report this feature had to correct.
INCOMPLETE = (
    f"Only {RECOGNISED} are recognised; a registry in any other form is invisible here — "
    "point at one with `claude-bp-plan adopt --brief <file>`."
)


def unenumerable(text: str) -> bool:
    """True when a document tracks something this cannot count."""
    return not open_items(text) and not _DONE_ITEM.search(text)


def brief(ctx: GitContext, path: Path) -> str:
    """The instruction handed to the session, and the check that closes it.

    Filename patterns cannot tell a curated registry from a session's scratch note, and
    prose cannot be parsed into a handoff by regular expressions — but a model reading the
    document can do both, and the arithmetic above says whether it did. So this is not the
    plugin asking nicely; it is the plugin delegating a mechanical job it cannot do and
    keeping the verification for itself.
    """
    relative = path.relative_to(ctx.worktree_root).as_posix()
    total, migrated = coverage(ctx, path)
    text = path.read_text(encoding="utf-8", errors="replace")
    if unenumerable(text):
        # Handing over a document with an empty item list and the words "for each item"
        # is instructions for nothing. Say what is actually true instead.
        return "\n".join([
            f"{relative} is not in a shape this can enumerate — it recognises only "
            f"{RECOGNISED}, and this is not one.",
            f"{migrated} task(s) in the ledger name it as their source.",
            "",
            "Read it yourself. For anything it tracks that is not already in the ledger:",
            "",
            '  claude-bp-plan park "<title>" --paths <files> --note "<what is known, what',
            f'    was ruled out, where it stands>" --source {relative}',
            "",
            "`--check` can tell you how many tasks came from here, but NOT how many are",
            "left, because it cannot read this format. Do not take a count from it.",
            "",
            f"If it is curated and should stay the source of truth: "
            f"claude-bp-plan adopt --ignore {relative}",
        ])
    items = open_items(text)
    listed = "\n".join(f"  - {item}" for item in items[:12])
    more = f"\n  … and {len(items) - 12} more" if len(items) > 12 else ""
    return "\n".join([
        f"{relative} tracks {total} open item(s); {migrated} of them are in the ledger.",
        "",
        listed + more,
        "",
        "For each item NOT yet in the ledger, read enough of the repository to fill in a",
        "real handoff, then run:",
        "",
        '  claude-bp-plan park "<title>" --paths <files> --note "<what is known, what was',
        f'    ruled out, where it stands>" --source {relative}',
        "",
        "`park` refuses a title with no files and no substance, so a thin one will not land.",
        f"Run `claude-bp-plan adopt --check {relative}` when you are done: it counts what is",
        "left rather than taking your word for it.",
        "",
        "If this document is curated by hand and should stay the source of truth, say so",
        f"once and it stops being raised: claude-bp-plan adopt --ignore {relative}",
    ])


def parked_by_hand(ctx: GitContext) -> list[Path]:
    """TODO files a session wrote because the ledger could not park a task yet.

    Only this repository's own files — tracked, or untracked and not ignored — which is
    what `git ls-files` lists, and it stops at a submodule and at a nested repository.
    Walking the directory reached both: the upgrade rewrote a submodule's `TODO-v2.md` to a
    pointer, leaving ` m vendor/upstream` in the founder's status, and filed a card for it.
    Decision 0005 bounds this write to files a session wrote as a stand-in, and a session
    writes into this repository, not into the ones it vendors.

    A session's by the record of it, never by the name alone: a transcript of this repository
    holds the Write that created the file (`made_by_a_session`), and no commit had it before
    that Write. The name only picks what is worth looking for: a committed, hand-kept
    `docs/TODO-launch-checklist.md` matched it and would have been rewritten to a pointer. A
    file no session made is left where it is, and `registries` reports it if it tracks work.
    """
    root = ctx.worktree_root
    listed = _git_out(root, ["ls-files", "-z", "--cached", "--others", "--exclude-standard",
                             "--", ":(glob)**/TODO-*.md"])
    named = [relative for relative in sorted(set(listed.split("\0")))
             if _PARKED_BY_HAND.search(relative)
             and not any(part in _SKIP for part in PurePosixPath(relative).parts)
             and not is_ignored(ctx, relative) and not _a_pointer(root / relative)]
    made = made_by_a_session(ctx, set(named)) if named else {}
    return [root / relative for relative in named
            if relative in made and not _committed_before(root, relative, made[relative])]


def _a_pointer(path: Path) -> bool:
    """Whether this file is one `adopt` already left, or cannot be read at all."""
    try:
        return POINTER in path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return True


# A Write that made a new file, as the harness files its result: `toolUseResult` of type
# `create` with the absolute `filePath` (Claude Code 2.1.3xx). An update is `update`, so a file
# that was there before the session wrote to it never reads as the session's.
_CREATED = b'"type":"create"'


def made_by_a_session(ctx: GitContext, wanted: set[str]) -> dict[str, float]:
    """Of `wanted`, paths relative to a tree, those a Write of a session of this repository
    created, in any of its trees, each with the earliest moment one did."""
    from . import spend

    names = {PurePosixPath(relative).name.encode() for relative in wanted}
    made: dict[str, float] = {}
    for transcript in spend.transcripts(ctx):
        try:
            with open(transcript, "rb") as handle:
                found = [_created(raw) for raw in handle
                         if _CREATED in raw and any(name in raw for name in names)]
        except OSError:
            continue
        for file_path, when in filter(None, found):
            relative = _in_a_tree(ctx, file_path)
            if relative in wanted:
                made[relative] = min(when, made.get(relative, when))
    return made


def _created(raw: bytes) -> tuple[str, float] | None:
    """(the file a Write created, when) where this transcript line records one."""
    from . import founder

    try:
        entry = json.loads(raw)
    except ValueError:
        return None
    result = entry.get("toolUseResult") if isinstance(entry, dict) else None
    if not isinstance(result, dict) or result.get("type") != "create" \
            or not isinstance(result.get("filePath"), str):
        return None
    return result["filePath"], founder.moment(entry.get("timestamp"))


def _in_a_tree(ctx: GitContext, file_path: str) -> str:
    """`file_path` relative to the working tree of this repository it lies in, or "": a tree
    under the plugin's home first, then any tree git lists, then the main checkout."""
    from . import gitpolicy, worktree
    from .gitctx import GitError

    try:
        path = hostos.resolve(Path(file_path))
        home, main = hostos.resolve(worktree.home_of(ctx)), worktree.main_checkout(ctx)
        trees = gitpolicy.working_trees(ctx)
    except (OSError, GitError):
        return ""
    if path.is_relative_to(home) and len(path.relative_to(home).parts) > 1:
        return PurePosixPath(*path.relative_to(home).parts[1:]).as_posix()
    for tree in sorted(trees, key=lambda tree: -len(tree.parts)) + [main]:
        if path.is_relative_to(tree):
            return path.relative_to(tree).as_posix()
    return ""


def _committed_before(tree: Path, relative: str, moment: float) -> bool:
    """Whether a commit already held this path before `moment`: then it was somebody's file
    before the session created one of that name, and that one is not the session's to adopt."""
    added = _git_out(tree, ["log", "--all", "--diff-filter=A", "--format=%ct", "--", relative])
    return any(int(stamp) < moment for stamp in added.split() if stamp.isdigit())


def adopt(ctx: GitContext, path: Path) -> str:
    """Move one hand-written TODO into the ledger, leaving a pointer where it stood.

    The original is rewritten rather than deleted. Anything that linked to it still
    resolves, and there is exactly one place the task now lives — which is the entire point
    of adopting it at all.

    The whole text outlives the rewrite, wherever it was. A card's body is cut at
    `plan.MAX_BODY_CHARS`, and the pointer used to say the rest was "in git history" for a
    note git had never seen: an untracked 24 KB `notes/TODO-ideas.md` came out of a first
    session start as 180 bytes, its end nowhere on disk. A note HEAD holds as it stands is
    left to git; any other is kept whole under `ADOPTED`, and the pointer says where.
    """
    from . import plan

    text = path.read_text(encoding="utf-8")
    relative = path.relative_to(ctx.worktree_root).as_posix()
    held = _held_by_git(ctx.worktree_root, relative)
    title = _title_of(text) or path.stem.replace("-", " ").replace("_", " ")
    task = plan.park(
        ctx,
        title=title,
        body=f"Adopted from `{relative}`.\n\n{text.strip()}",
        branch=ctx.branch,
        paths=_paths_in(text, ctx.worktree_root) or [relative],
    )
    where = "the text is in the task and in git history"
    if not held:
        kept = store.tier_a(ctx, ADOPTED, f"{task.id}-{path.name}")
        store.ensure_dir(kept.parent)
        store.atomic_write(kept, text, mode=0o644)
        where = ("git never held this text, so the whole of it is kept in "
                 f"`{kept.relative_to(ctx.worktree_root).as_posix()}`")
    store.atomic_write(
        path,
        f"# {title}\n\n{POINTER} {task.id}.\n\n"
        f"    claude-bp-plan show {task.id}\n\n"
        f"Kept as a pointer so links to this path still resolve; {where}.\n",
        mode=0o644,
    )
    return task.id


def _held_by_git(tree: Path, relative: str) -> bool:
    """Whether HEAD holds this file with exactly the text on disk: tracked, and nothing about
    it staged, modified or untracked."""
    if not _git_out(tree, ["ls-files", "--cached", "--", relative]).strip():
        return False
    try:
        status = subprocess.run(
            ["git", "status", "--porcelain", "--", relative], cwd=str(tree),
            capture_output=True, encoding="utf-8", errors="surrogateescape", timeout=60,
            env=quiet_env(),
        )
    except OSError:
        return False
    return status.returncode == 0 and not status.stdout.strip()


def _title_of(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip().lstrip("#").strip()
        if stripped:
            return stripped[:plan_title_limit()]
    return ""


def plan_title_limit() -> int:
    from . import plan

    return plan.MAX_TITLE_CHARS


def _paths_in(text: str, root: Path) -> list[str]:
    """Repository files the note mentions — the ones the next session has to open.

    Only tokens that exist. A hand-written TODO is prose, and prose is full of things that
    look like filenames; keeping the ones that resolve is what makes the difference
    between a file list and a guess.
    """
    found: list[str] = []
    for token in re.findall(r"[\w./-]+\.[A-Za-z0-9]{1,6}", text):
        candidate = token.strip(".,;:()[]`'\"")
        if candidate and hostos.exists(root / candidate) and candidate not in found:
            found.append(candidate)
    return found[:12]


def line(ctx: GitContext) -> str:
    """One line when a session parked work in a scratch TODO file instead of the ledger.

    Not the checkbox documents `claude-bp-plan adopt` lists: counted at every start, they were
    a pack's reference checklists and the founder's curated lists, and nobody acted on the
    count (decision 0143). A scratch file is a session's stand-in for a card, and only that.
    """
    scratch = parked_by_hand(ctx)
    if not scratch:
        return ""
    # Named with the call that absorbs it, the way the worktree refusal names the destination
    # instead of describing the genre of thing to do (#27, restated as #65).
    biggest = scratch[0].relative_to(ctx.worktree_root).as_posix()
    return (f"{len(scratch)} scratch TODO file(s) tracked outside the work ledger — "
            f"`claude-bp-plan adopt --brief {biggest}` to migrate")
