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
import errno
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


# The release of the oldest repair kept that touches Tier B alone: 0048, v2.15.0. A repair
# lives 30 days from its release, and then one that touches Tier B alone goes, with its tests
# (decision 0168). A clone whose last repair ran before this date missed some of those, and its
# Tier B is reset in their place. Moved forward whenever such a repair goes.
RESET_BEFORE = "2026-11-12"
# What those deleted repairs fixed in Tier B: crashes of things that are not gates (0009), the
# compaction demand's marker (0016), the shared token and the dead runs' tokens (0028, 0042), the
# greens stamped over a changed tracked file (0029, 0043). What an interrupted reindex set aside
# (0018) is put back, not taken: it can be the only copy of `verbatim/` and `inbox/`.
_FIXED_BY_GONE_REPAIRS = ("defects.jsonl", "compaction-notes-demanded.json", "verifying.nonce",
                          "verifying", "green")


def _reset_what_the_gone_repairs_left(ctx: GitContext) -> str:
    """What the deleted repairs fixed, dropped in a clone that never ran them (decision 0168).

    Only that: everything else in Tier B is a session's or the founder's word (a declined push
    gate, an unspent `+merge`, a merge's accepted patch) and stays. The pull-request log, the
    open items and the inboxes those repairs also tidied are kept: a wrong number is learned
    again and an item expires, while the same file holds records nothing rebuilds. A ledger
    with no run on record is a clone that never ran an older version.
    """
    ran = [str(entry.get("at") or "") for entry in _done(ctx).values() if isinstance(entry, dict)]
    root = store.tier_b(ctx)
    if not ran or max(ran) >= RESET_BEFORE or not hostos.is_dir(root):
        return ""
    back = store.restore_carried(ctx)
    gone = [root / name for name in _FIXED_BY_GONE_REPAIRS if hostos.exists(root / name)]
    for entry in gone:
        if hostos.is_dir(entry):
            hostos.remove_tree(entry)
        else:
            hostos.unlink(entry)
    return (f"reset Tier B, last repaired before {RESET_BEFORE}: {len(gone)} record(s) the "
            "deleted repairs would have fixed dropped"
            + (f"; {', '.join(sorted(set(back)))} an interrupted reindex set aside put back" if back else ""))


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
    reset = _reset_what_the_gone_repairs_left(ctx)
    changed: list[str] = [reset] if reset else []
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


def _reopen_pull_requests_github_has_open(ctx: GitContext) -> str:
    """Card 0124: records kept as merged whose number GitHub lists as open, open again under the
    head GitHub has them on; the branch one was filed under by mistake gets back its own record.

    #477, opened as `(cd <tree> && gh pr create --head fix/founder-defaults-delegation …)`, was
    filed under the branch the session stood on and settled as merged there by the trunk, and
    the founder's `+merge` never named it. One `gh pr list`; left to the next start while there is
    no record to ask about, or no `gh` to ask, so it is never marked done without asking.
    """
    from . import pullrequest

    reopened = pullrequest.reopen_what_github_has_open(ctx)
    if reopened is None:
        raise Unfinished("")
    return f"{reopened} pull request(s) recorded as merged that GitHub has open, open again " \
        "under the branch GitHub has them on" if reopened else ""


def _keep_the_heads_of_merged_pull_requests(ctx: GitContext) -> str:
    """Card 0199 (#522): each merged record settled before 2.30.2 kept heads gets the one GitHub
    merged, and each merged pull request with no record left here (aged out) leaves its head, so
    a branch inside one is not named as abandoned. One `gh pr list`; left to the next start while
    GitHub cannot be asked, so it is never marked done without asking.
    """
    from . import pullrequest

    filled = pullrequest.fill_merged_heads(ctx)
    if filled is None:
        raise Unfinished("")
    return f"{filled} merged pull request(s) given the head GitHub merged" if filled else ""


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

    # A database it could not drop is named, with why: it went quietly before (#513).
    stays: list[str] = []
    cleaned = worktree.finish_removals(ctx, notes=stays)
    if not cleaned:
        return ""
    shown = ", ".join(cleaned[:3])
    more = f" (+{len(cleaned) - 3} more)" if len(cleaned) > 3 else ""
    left = "".join(f"; {line}" for line in stays)
    return (f"finished the cleanup of {len(cleaned)} item(s) left by a removed worktree: "
            f"{shown}{more}{left}")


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
    another file of that name. How many moved. One the tree's index holds stays: its commit
    put it there, ignore rule or not, and moved it read as ` D` and kept the tree (card 0175)."""
    from . import attempts

    tracked = set(_attempts_listed(tree))
    moved = 0
    for path in sorted((tree / store.TIER_A_DIRNAME / attempts.ATTEMPTS_DIR).glob("*.md")):
        if f"{_ATTEMPTS}/{path.name}" in tracked:
            continue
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


_ATTEMPTS = f"{store.TIER_A_DIRNAME}/attempts"


def _attempts_listed(tree: Path, *flags: str) -> list[str]:
    """The attempts this tree's index holds, as `git ls-files` names them from its root;
    `--deleted` for those missing from the tree. Raises `Unfinished` when git cannot say."""
    try:
        listed = subprocess.run(
            ["git", "ls-files", "-z", *flags, "--", _ATTEMPTS], cwd=str(tree), capture_output=True,
            timeout=60, env=quiet_env())
    except (OSError, subprocess.SubprocessError) as exc:
        raise Unfinished("") from exc
    if listed.returncode != 0:
        raise Unfinished("")
    names = listed.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    return [name for name in names if name.endswith(".md") and "/" not in name[len(_ATTEMPTS) + 1:]]


def _put_back_attempts_0046_took(ctx: GitContext) -> str:
    """Committed attempts revision 1 of repair 0046 moved out of linked trees, put back (card 0175).

    It moved every attempt of a tree whose rules ignore the folder, tracked ones too: each read
    as ` D` in `git status` and kept its tree from the sweep (twenty trees on a founder's clone).
    Restored from the tree's index, which is the founder's commit put back, not rewritten. A
    deletion the tree staged is a choice and stays. The copy 0046 left in the main checkout, by
    the file's name or under the tree's, goes where it is untracked there and byte-identical to
    the restored file; one that differs is a later edit and stays.
    """
    from . import attempts, worktree

    main = hostos.resolve(worktree.main_checkout(ctx))
    home = main / _ATTEMPTS
    kept_by_main = set(_attempts_listed(main))
    back = dropped = 0
    for tree in _trees_of(ctx):
        if tree == main or not attempts.ignored_in(tree):
            continue
        gone = _attempts_listed(tree, "--deleted")
        if not gone:
            continue
        restored = subprocess.run(["git", "checkout", "--", *gone], cwd=str(tree),
                                  capture_output=True, timeout=60, env=quiet_env())
        if restored.returncode != 0:
            raise Unfinished(f"{back} attempt(s) put back; git refused in {tree}" if back else "")
        back += len(gone)
        for name in gone:
            dropped += _drop_the_copy_0046_left(tree, tree / name, home, kept_by_main)
    said = [f"{back} committed attempt(s) repair 0046 had moved out put back in their worktrees"] \
        if back else []
    if dropped:
        said.append(f"{dropped} identical copy(ies) it left in the main checkout dropped")
    return "; ".join(said)


def _drop_the_copy_0046_left(tree: Path, restored: Path, home: Path, kept_by_main: set) -> int:
    """Remove the main checkout's untracked copy of `restored` where its bytes are the same."""
    try:
        wanted = restored.read_bytes()
    except OSError:
        return 0
    for copy in (home / restored.name, home / f"{restored.stem}-{tree.name}.md"):
        if f"{_ATTEMPTS}/{copy.name}" in kept_by_main or not hostos.exists(copy):
            continue
        try:
            if copy.read_bytes() == wanted:
                hostos.unlink(copy)
                return 1
        except OSError:
            continue
    return 0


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
    """Remove from `tree` each of `paths` git does not track there, files and folders, and what
    git does not track under a folder of them (`git clean -f -d -x`). How many entries went.

    The one way a repair deletes in a working tree. A tracked file is the founder's commit:
    deleted, it sits in every tree as ` D` that no card claims, and the Stop gate refuses the
    turn (repair 0073). Nothing goes when git cannot say what it tracks."""
    try:
        done = subprocess.run(["git", "--literal-pathspecs", "clean", "-f", "-d", "-x", "--",
                               *(str(path) for path in paths)],
                              cwd=str(tree), capture_output=True, encoding="utf-8",
                              errors="surrogateescape", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return 0
    return len(done.stdout.splitlines()) if done.returncode == 0 else 0


# What `claude-bp carry` takes out of the main checkout (card 0155, decision 0181). Nothing a
# session commits there reaches `origin` (the trunk is not vouched, its push is refused), and a
# copy left there refuses the checkout's fast-forward once the trunk holds the same path, even
# an identical one. That is why a record has to MOVE into a worktree, staged, to reach a commit.
# `config.json` is never moved: one that differs from its commit only in retired keys (what the
# gone repairs 0004 and 0006 left) is put back; any other difference is the founder's word.
CARRY_LOCK = "carry.lock"
_CARRY_KINDS = {"attempts": "dead end(s)", "options": "options comparison(s)",
                ADOPTED: "adopted note(s)"}
CARRY_COMMAND = "claude-bp carry"


class Carried:
    """What one carry did, and what it would only name."""

    def __init__(self) -> None:
        self.moved: dict[str, list[str]] = {kind: [] for kind in _CARRY_KINDS}
        self.renamed: list[tuple[str, str]] = []
        self.held: list[str] = []
        self.ignored_joined = 0
        self.ignored_file = ""
        self.ignored_put_back = False
        self.dropping: list[str] = []
        self.staged_edit: list[str] = []
        self.differing: list[str] = []
        self.unmoved: list[str] = []
        self.overruled: list[str] = []
        self.ignored_taken = 0
        self.left: list[str] = []
        self.config = ""
        self.unstaged: list[str] = []
        self.unreadable: list[str] = []


def _an_ignore_record(entry: str, base: str) -> bool:
    """Whether one `git status --porcelain` entry is the main checkout's leave-alone file or an
    aside of it: untracked; ` M`, tracked once a carry's commit reached the trunk and then edited
    by a `--ignore` there; or `M `/`MM`, that edit staged, which a carry names."""
    rel = f"{base}/{IGNORED}"
    return (entry == f"?? {rel}" or entry.startswith(f"?? {rel}.carry-")
            or (entry[3:] == rel and "M" in entry[:2]))


def _main_records(main: Path) -> tuple[list[str], bool]:
    """The records of this plugin's that the main checkout holds and git neither tracks nor
    ignores there, as paths from its root, and whether its `config.json` differs from the index.
    One `git status`: a session start asks it."""
    from . import config

    base = store.TIER_A_DIRNAME
    # The leave-alone file and an aside a broken carry left beside it, one record; not the
    # `.broken` copy `_quarantine_unreadable_state` set aside, which no carry takes.
    asked = [f"{base}/{kind}" for kind in _CARRY_KINDS] + [
        f"{base}/{IGNORED}", f"{base}/{IGNORED}.carry-*", f"{base}/{config.CONFIG_NAME}"]
    out = _git_out(main, ["-c", "core.quotepath=off", "status", "--porcelain", "-z",
                          "--untracked-files=all", "--", *asked])
    untracked, config_changed = [], False
    for entry in out.split("\0"):
        if _an_ignore_record(entry, base):
            untracked.append(f"{base}/{IGNORED}")
        elif entry.startswith("?? "):
            untracked.append(entry[3:])
        elif len(entry) > 3 and entry[3:] == f"{base}/{config.CONFIG_NAME}" and entry[1] == "M":
            config_changed = True
    return sorted(set(untracked)), config_changed


def _tree_ignores(tree: Path, paths: list[str]) -> set[str]:
    """Which of `paths` this tree's own rules keep out of git: moved there, `git add` refuses
    them and the tree's removal deletes them."""
    if not paths:
        return set()
    from .gitctx import _run

    ignored = set(_run(["-c", "core.quotepath=off", "check-ignore", "--", *paths], tree,
                       check=False).splitlines())
    return {path for path in paths if path in ignored}


def _config_put_back(main: Path) -> tuple[bytes | None, bytes | None]:
    """(the main checkout's `config.json` bytes as judged, its committed bytes) where the two
    differ only in `config.RETIRED_KEYS`; (judged, None) where they differ otherwise."""
    from . import config

    rel = f"{store.TIER_A_DIRNAME}/{config.CONFIG_NAME}"
    try:
        now = (main / rel).read_bytes()
    except OSError:
        return None, None
    committed = _git_bytes(main, ["show", f"HEAD:{rel}"])
    if committed is None or committed == now:
        return None, None

    def without_retired(raw: bytes) -> dict | None:
        try:
            parsed = json.loads(raw.decode("utf-8-sig"))
        except ValueError:
            return None
        if not isinstance(parsed, dict):
            return None
        return {key: value for key, value in parsed.items() if key not in config.RETIRED_KEYS}

    ours, theirs = without_retired(now), without_retired(committed)
    if ours is None or ours != theirs:
        return now, None
    return now, committed


def _free_name(tree: Path, rel: str, main_name: str) -> str:
    """The first of `<stem>-<main>`, `<stem>-<main>-2`, … beside `rel` that this tree neither
    holds on disk nor tracks: no file of the tree is ever overwritten."""
    path = PurePosixPath(rel)
    tracked = set(_git_out(tree, ["ls-files", "-z", "--", str(path.parent)]).split("\0"))
    count = 1
    while True:
        tail = f"-{main_name}" if count == 1 else f"-{main_name}-{count}"
        candidate = str(path.with_name(f"{path.stem}{tail}{path.suffix}"))
        if candidate not in tracked and not hostos.exists(tree / candidate):
            return candidate
        count += 1


def _move(source: Path, target: Path) -> str:
    """Move one file onto a name nothing holds, in one rename: no partial copy to leave in the tree
    (`shutil.move` copied where the rename failed, and on Windows a record held open stayed while
    its copy landed, review of card 0163). "" where it moved, else why it did not."""
    try:
        store.ensure_dir(target.parent)
        if hostos.exists(target):
            return "this tree took the name meanwhile"
        hostos.replace(source, target)
    except OSError as refused:
        if refused.errno == errno.EXDEV:
            return _move_across(source, target)
        return refused.strerror or type(refused).__name__
    return ""


def _move_across(source: Path, target: Path) -> str:
    """`_move` where the tree sits on another filesystem (WSL's /mnt/c and ~, a tmpfs), which one
    rename cannot cross: copied to a temporary name beside `target`, synced, renamed onto it, and
    only then the source removed. A failure at any step leaves the source and nothing in the tree:
    no partial copy under the real name, and no source lost. "" where it moved, else why not."""
    import tempfile

    temp = None
    try:
        data = source.read_bytes()
        handle, name = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
        temp = Path(name)
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(temp, source.stat().st_mode & 0o777)
        if hostos.exists(target):
            return "this tree took the name meanwhile"
        hostos.replace(temp, target)
        temp = target  # removed again below where the source cannot go
        hostos.unlink(source)
        temp = None
    except OSError as refused:
        return refused.strerror or type(refused).__name__
    finally:
        if temp is not None:
            hostos.unlink(temp)
    return ""


def _decisions_in(path: Path) -> dict | None:
    """A leave-alone file as it parses, or None where it is not a JSON object: `read_json`'s
    default would read a trailing comma as no decisions, and the file would be deleted."""
    try:
        parsed = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _decisions_of(raw: bytes | None) -> dict:
    """The decisions committed bytes of a leave-alone file hold, by `_key`; {} where they do not
    read or there are none."""
    parsed = None
    if raw is not None:
        with contextlib.suppress(ValueError):
            parsed = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(parsed, dict):
        return {}
    return {_key(key): value for key, value in parsed.items() if isinstance(key, str)}


def _committed_decisions(tree: Path) -> tuple[bytes | None, dict]:
    """A checkout's `adoption-ignored.json` as its HEAD has it, None where no commit has it, and
    the decisions those bytes hold."""
    committed = _git_bytes(tree, ["show", f"HEAD:{store.TIER_A_DIRNAME}/{IGNORED}"])
    return committed, _decisions_of(committed)


_NONE = object()


def _branched_with(tree: Path, main: Path) -> dict:
    """The decisions this tree's branch shares with the main checkout's HEAD: those of their merge
    base, or of the tree's HEAD where git names none. What the tree holds otherwise, it changed."""
    head = _git_out(main, ["rev-parse", "HEAD"]).strip()
    base = _git_out(tree, ["merge-base", "HEAD", head]).strip() if head else ""
    return _decisions_of(_git_bytes(tree, ["show", f"{base or 'HEAD'}:{store.TIER_A_DIRNAME}/{IGNORED}"]))


class _Sides:
    """What one carry of the leave-alone decisions weighs: this tree's own file (`own`, by
    spelling), what its branch shares with the main checkout (`tree_base`), what the main
    checkout's HEAD has (`base`), and whether a commit there has the file at all (`tracked`)."""

    def __init__(self, own: dict, tree: Path, main: Path) -> None:
        self.own = own
        self.tree_base = _branched_with(tree, main)
        self.committed, self.base = _committed_decisions(main)
        self.tracked = self.committed is not None

    def held(self, key: str) -> object:
        """What this tree's own file holds under `key`, in any spelling; `_NONE` where nothing."""
        return next((value for raw, value in self.own.items()
                     if isinstance(raw, str) and _key(raw) == key), _NONE)

    def spelling(self, key: str) -> str:
        """The spelling this tree's own file has for `key`, or `key` where it has none."""
        return next((raw for raw in self.own if isinstance(raw, str) and _key(raw) == key), key)

    def differing(self, path: Path) -> list[str]:
        """The decisions of the file at `path` that `weigh` finds this tree changed too."""
        record = _decisions_in(path) or {}
        return sorted(_key(raw) for raw, value in record.items()
                      if isinstance(raw, str) and self.weigh(_key(raw), value) == "differs")

    def weigh(self, key: str, value: object) -> str:
        """The main checkout's entry against this tree's: "join" it; "held" (the main checkout's
        commit has it as it stands, the tree holds it already, or, the file being untracked
        there, the tree's entry wins); or "differs", a tracked file's change the tree changed
        too. Whether the tree changed it is judged against what its branch shares with the main
        checkout, not that checkout's commit: a tree branched before the trunk moved still holds
        what it branched with, and its own commit is no change of the main checkout's (review of
        card 0163)."""
        held = self.held(key)
        if not self.tracked:
            return "join" if held is _NONE else "held"
        if value == self.base.get(key, _NONE) or held == value:
            return "held"
        return "join" if held == self.tree_base.get(key, _NONE) else "differs"


def _against_its_commit(main: Path, sides: _Sides) -> str:
    """For a main checkout's file a commit has: "staged" where its index differs from that
    commit, "none" where the file holds the commit's bytes (or does not read as bytes), else ""."""
    if not sides.tracked:
        return ""
    rel = f"{store.TIER_A_DIRNAME}/{IGNORED}"
    if _git_bytes(main, ["show", f":{rel}"]) != sides.committed:
        return "staged"
    try:
        return "none" if (main / rel).read_bytes() == sides.committed else ""
    except OSError:
        return "none"


def _main_decisions(main: Path, sides: _Sides) -> str:
    """What becomes of the main checkout's own `adoption-ignored.json`: "take" it; leave it as
    "none" (not there, or as its commit has it); or leave it and name it: "staged" (an edit staged
    there, the founder's index, which a put-back to the commit would not clear), "unreadable",
    "drops" (it lacks a decision its commit has: put back, that removal by the founder's hand would
    be undone), or "differs" (it changed a decision this tree changed too: put back, the main
    checkout's would be lost)."""
    path = main / store.TIER_A_DIRNAME / IGNORED
    if not hostos.exists(path):
        return "none"
    against = _against_its_commit(main, sides)
    if against:
        return against
    record = _decisions_in(path)
    if record is None:
        return "unreadable"
    keys = {_key(key): value for key, value in record.items() if isinstance(key, str)}
    if set(sides.base) - set(keys):
        return "drops"
    if any(sides.weigh(key, value) == "differs" for key, value in keys.items()):
        return "differs"
    return "take"


def _ignore_decisions_carriable(main: Path, tree: Path) -> bool:
    """Whether a carry would take anything of the main checkout's leave-alone decisions: its own
    file is one to take, or some aside there reads and holds no change this tree changed too (one
    that does, carry keeps and only names: the start would name the command at every start for
    good), and this tree's own file, where it has one, reads too."""
    folder, own = main / store.TIER_A_DIRNAME, tree / store.TIER_A_DIRNAME / IGNORED
    record = _decisions_in(own) if hostos.exists(own) else {}
    if record is None:
        return False
    sides = _Sides(record, tree, main)
    if _main_decisions(main, sides) == "take":
        return True
    return any(_decisions_in(path) is not None and not sides.differing(path)
               for path in folder.glob(f"{IGNORED}.carry-*") if hostos.exists(path))


def _aside(folder: Path) -> None:
    """The main checkout's `adoption-ignored.json` renamed, in one rename, to a fresh
    `.carry-<uuid>` beside it: no name a pid repeats, and no window between two calls in which a
    `--ignore` landing could be lost (review of card 0163)."""
    import uuid

    with contextlib.suppress(OSError):  # gone already: another carry took it, or none was there
        hostos.replace(folder / IGNORED, folder / f"{IGNORED}.carry-{uuid.uuid4().hex}")


def _put_back_decisions(folder: Path, committed: bytes) -> bool:
    """The committed bytes written where the main checkout's file was, created only where nothing
    holds that name: a `--ignore` that landed meanwhile is set aside too, and taken with the rest."""
    for _attempt in range(5):
        try:
            handle = os.open(folder / IGNORED,
                             os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o644)
        except OSError as refused:
            if not hostos.exists_error(refused):
                return False
            _aside(folder)
            continue
        with os.fdopen(handle, "wb") as out:
            out.write(committed)
        return True
    return False


def _set_aside_ignore_decisions(main: Path, take: bool, committed: bytes | None
                                ) -> tuple[list[Path], bool]:
    """Every aside of the main checkout's leave-alone decisions: its own file, where `take`,
    renamed to a name of its own beside it, and those a broken carry left. A `--ignore` landing
    meanwhile writes a fresh file the next carry takes, and no entry is lost. A file a commit has is
    put back to those bytes; whether it was, second."""
    folder = main / store.TIER_A_DIRNAME
    put_back = False
    if take:
        _aside(folder)
        if committed is not None:
            put_back = _put_back_decisions(folder, committed)
    return sorted(folder.glob(f"{IGNORED}.carry-*")), put_back


def _joined(sides: _Sides, records: list[tuple[Path, dict]], done: Carried) -> list[Path]:
    """`sides.own` with each entry of `records` `weigh` joins, under the spelling `own` has;
    an untracked file's value the tree's won over is named. The asides holding a change the tree
    changed too: kept, and named."""
    kept = []
    for path, record in records:
        for key, value in ((_key(raw), value) for raw, value in record.items() if isinstance(raw, str)):
            verdict = sides.weigh(key, value)
            held = sides.held(key)
            if verdict == "join":
                sides.own[sides.spelling(key)] = value
                done.ignored_joined += 1
            elif verdict == "differs":
                kept.append(path)
            elif not sides.tracked and held != value:
                done.overruled.append(f"{key} (the main checkout's: {json.dumps(value, sort_keys=True)})")
    return kept


def _read_asides(main: Path, asides: list[Path], done: Carried) -> list[tuple[Path, dict]]:
    """Each aside that reads, with its decisions; one that does not is left under its name and
    named: put back under the file's own name, a `--ignore` would read it as none and write over
    it."""
    read = []
    for path in asides:
        record = _decisions_in(path)
        if record is None:
            done.unreadable.append(path.relative_to(main).as_posix())
        else:
            read.append((path, record))
    return read


def _carry_ignore_decisions(main: Path, tree: Path, done: Carried) -> str:
    """The main checkout's leave-alone decisions no commit there has, joined into this tree's own
    file; a file a commit has is put back to it. The path to stage, or "" when nothing was joined."""
    rel = f"{store.TIER_A_DIRNAME}/{IGNORED}"
    own = _decisions_in(tree / rel) if hostos.exists(tree / rel) else {}
    if own is None:
        done.unreadable.append(rel)
        return ""
    sides = _Sides(own, tree, main)
    state = _main_decisions(main, sides)
    named = {"unreadable": done.unreadable, "drops": done.dropping, "staged": done.staged_edit,
             "differs": done.differing}.get(state)
    if named is not None:
        named.append(rel if state != "differs" else f"{rel} ({', '.join(sides.differing(main / rel))})")
    asides, done.ignored_put_back = _set_aside_ignore_decisions(main, state == "take", sides.committed)
    read = _read_asides(main, asides, done)
    before = done.ignored_joined
    kept = _joined(sides, read, done)
    done.differing += [f"{path.relative_to(main).as_posix()} ({', '.join(sides.differing(path))})"
                       for path in dict.fromkeys(kept)]
    if done.ignored_joined > before:
        store.write_json(tree / rel, sides.own, mode=0o644)
        done.ignored_file = rel
    for path, _record in read:
        if path not in kept:
            hostos.unlink(path)
            done.ignored_taken += 1
    return done.ignored_file


def _carry_record(main: Path, tree: Path, rel: str, done: Carried) -> str:
    """One record from the main checkout into the same path of this tree, or beside a different
    file of that name; removed only, where the tree holds it byte for byte. The path to stage."""
    kind = PurePosixPath(rel).parts[2] if len(PurePosixPath(rel).parts) > 3 else ""
    if kind not in _CARRY_KINDS:
        return ""
    source, target = main / rel, tree / rel
    if hostos.exists(target):
        try:
            same = source.read_bytes() == target.read_bytes()
        except OSError:
            return ""
        if same:
            hostos.unlink(source)
            done.held.append(rel)
            return ""
        target = tree / _free_name(tree, rel, main.name)
    why = _move(source, target)
    if why:
        done.unmoved.append(f"{rel} ({why})")
        return ""
    moved = target.relative_to(tree).as_posix()
    if moved != rel:
        done.renamed.append((rel, moved))
    done.moved[kind].append(moved)
    return moved


def carry(ctx: GitContext) -> Carried:
    """Move the records the main checkout holds and no commit has into this worktree, staged.

    Raises `ValueError` in the main checkout itself, where nothing committed reaches `origin`,
    and `store.LockTimeout` while another session carries. Callers print, never trace."""
    from . import worktree

    main = hostos.resolve(worktree.main_checkout(ctx))
    tree = hostos.resolve(ctx.worktree_root)
    if not ctx.is_worktree or main == tree:
        raise ValueError("the main checkout")
    done = Carried()
    with store.file_lock(store.tier_b(ctx, CARRY_LOCK)):
        records, config_changed = _main_records(main)
        skipped = _tree_ignores(tree, records)
        done.left = sorted(skipped)
        staged = [(_carry_ignore_decisions(main, tree, done) if PurePosixPath(rel).name == IGNORED
                   else _carry_record(main, tree, rel, done))
                  for rel in records if rel not in skipped]
        staged = [rel for rel in staged if rel]
        if staged and subprocess.run(["git", "add", "--", *staged], cwd=str(tree),
                                     capture_output=True, timeout=120).returncode != 0:
            done.unstaged = staged
        if config_changed:
            done.config = _put_back_config(main, *_config_put_back(main))
    return done


def _put_back_config(main: Path, judged: bytes | None, committed: bytes | None) -> str:
    """"put back" or "founder's", or "" when it matches its commit after all, as `_config_put_back`
    judged it. Read again right before it is written, and written only over the bytes judged, so a
    `claude-bp set` landing meanwhile stays."""
    from . import config

    if judged is None:
        return ""
    if committed is None:
        return "founder's"
    path = main / store.TIER_A_DIRNAME / config.CONFIG_NAME
    try:
        if path.read_bytes() != judged:
            return "founder's"
        store.atomic_write(path, committed, mode=path.stat().st_mode & 0o777)
    except OSError:
        return "founder's"
    return "put back"


def _carried_lines(done: Carried) -> list[str]:
    """What the carry moved, per kind, and where it put a record under a new name."""
    lines = [f"moved {len(paths)} {_CARRY_KINDS[kind]} into this worktree, staged"
             for kind, paths in done.moved.items() if paths]
    lines += [f"  {old} is another record under a name this tree holds: carried as {new}"
              for old, new in done.renamed]
    main_copy = "put back to its commit" if done.ignored_put_back else "removed"
    if done.ignored_file:
        lines.append(f"joined {done.ignored_joined} leave-alone decision(s) into this tree's "
                     f"{IGNORED}, staged; the main checkout's copy {main_copy}")
    elif done.ignored_put_back:
        lines.append(f"{IGNORED} in the main checkout put back to its commit: this tree or that "
                     "commit already holds every decision it added")
    elif done.ignored_taken:
        lines.append(f"{IGNORED}: this tree already holds every decision the main checkout's "
                     "copy had; the main checkout's copy removed")
    if done.overruled:
        lines.append(f"  this tree's own {IGNORED} entry kept over the main checkout's for: "
                     + "; ".join(done.overruled))
    if done.held:
        lines.append(f"{len(done.held)} record(s) this tree already holds byte for byte: removed "
                     "from the main checkout")
    return lines


def _differing_lines(done: Carried) -> list[str]:
    """What the carry left because the tree changed the same decision: the main checkout's file,
    put back by `git checkout --` once settled; an aside, which git does not track and so refuses
    that, deleted by hand."""
    asides = [entry for entry in done.differing if ".carry-" in entry.split(" (")[0]]
    files = [entry for entry in done.differing if entry not in asides]
    said = "left as it is, decision(s) it changed differ from this tree's own changes to them"
    lines = []
    if files:
        lines.append(f"{said}: {', '.join(files)}; settle each in this tree's copy, then "
                     "`git checkout -- <path>` in the main checkout")
    if asides:
        lines.append(f"{said}: {', '.join(asides)}; settle each in this tree's copy, then delete "
                     "that aside file by hand")
    return lines


def _left_lines(done: Carried) -> list[str]:
    """What the carry left, and why."""
    from . import config

    lines = []
    if done.left:
        lines.append("left in the main checkout, this tree's own rules keep them out of git: "
                     + ", ".join(PurePosixPath(p).name for p in done.left))
    if done.unreadable:
        lines.append(f"left as it is, it does not read as a JSON object: {', '.join(done.unreadable)}; "
                     "fix it by hand, then run `claude-bp carry` again")
    if done.dropping:
        lines.append(f"left as it is, it lacks leave-alone decision(s) its commit has: "
                     f"{', '.join(done.dropping)}; a removal reaches a commit only from a worktree: "
                     "make the removal, and its additions too, in this tree's copy, then "
                     "`git checkout -- <path>` in the main checkout")
    lines += _differing_lines(done)
    if done.staged_edit:
        lines.append(f"left as it is, an edit of it is staged in the main checkout: "
                     f"{', '.join(done.staged_edit)}; nothing committed there reaches a pull request: "
                     "`git restore --staged <path>` there, then run `claude-bp carry` again")
    if done.unmoved:
        lines.append("left in the main checkout, moving it into this tree failed: "
                     f"{', '.join(done.unmoved)}; close what holds it and run `claude-bp carry` "
                     "again, or move it by hand")
    if done.unstaged:
        lines.append("moved but not staged, `git add` refused: " + ", ".join(done.unstaged))
    if done.config == "put back":
        lines.append(f"{config.CONFIG_NAME} in the main checkout put back to its commit: it "
                     "differed only in keys of features since cut")
    elif done.config:
        lines.append(f"{config.CONFIG_NAME} in the main checkout differs from its commit in the "
                     "founder's own switches: left as it is, not staged")
    return lines


def carry_report(done: Carried) -> list[str]:
    """What `claude-bp carry` says it did, per kind, and what it left and why."""
    lines = _carried_lines(done) + _left_lines(done)
    if not lines:
        return ["nothing to carry: the main checkout holds no record of this plugin's that no "
                "commit has"]
    moved = any(done.moved.values()) or done.ignored_file
    return lines + (["commit them in your next pull request"] if moved else [])


def carry_line(ctx: GitContext) -> str:
    """One line at the start of a session in a linked worktree while the main checkout holds
    anything `claude-bp carry` would move or put back; said at every such start, since they
    stay until carried. "" once nothing is left, or only what it would name and leave."""
    if not ctx.is_worktree:
        return ""
    from . import worktree

    main = hostos.resolve(worktree.main_checkout(ctx))
    tree = hostos.resolve(ctx.worktree_root)
    if main == tree:
        return ""
    records, config_changed = _main_records(main)
    skipped = _tree_ignores(tree, records)
    movable = [rel for rel in records if rel not in skipped and (
        PurePosixPath(rel).name != IGNORED or _ignore_decisions_carriable(main, tree))]
    if not movable and not (config_changed and _config_put_back(main)[1] is not None):
        return ""
    return ("\nThe main checkout holds records of this plugin's no commit has, which refuse its "
            f"fast-forward: in your own worktree run `{CARRY_COMMAND}`, then commit them in your "
            "next pull request.")


def _drop_the_green_record_from_before_1_5(ctx: GitContext) -> str:
    """`last-green.json`, the green record before 1.5, untracked in any tree: no writer is
    left, so it sat in `git status` for good. Not carried: a green record is evidence of one
    clone, not history. A committed one is the founder's and stays (`drop_untracked`)."""
    from . import evidence

    dropped = 0
    for tree in _trees_of(ctx):
        path = tree / store.TIER_A_DIRNAME / evidence.GREEN_FILE
        if hostos.exists(path):
            dropped += drop_untracked(tree, [path])
    return f"{dropped} green record(s) from before 1.5 no commit held, dropped" if dropped else ""


# What the Stop gate's line said before 0167 moved it to its own `systemMessage`.
_SAID_WHAT_A_CARD_NAMES = "now names what this session wrote"


def _a_queued_card_line(note: object) -> bool:
    """The Stop gate's old line naming the card that holds a session's files, not yet delivered."""
    return (isinstance(note, dict) and note.get("delivered_at") is None
            and _SAID_WHAT_A_CARD_NAMES in str(note.get("text") or ""))


def _drop_queued_card_lines(box: Path) -> int:
    """Drop the old line from one inbox box; how many went. A box with none of it, or one that
    does not parse, is not rewritten."""
    found = store.read_json(box, default=None)
    if not isinstance(found, list) or not any(_a_queued_card_line(note) for note in found):
        return 0
    with store.guarded_json(box, default=[]) as held:
        notes = held[0] if isinstance(held[0], list) else []
        held[0] = [note for note in notes if not _a_queued_card_line(note)]
    return len(notes) - len(held[0])


def _drop_the_queued_lines_of_what_a_card_names(ctx: GitContext) -> str:
    """The Stop gate's line naming the card that now holds what a session wrote, queued in the
    session's own inbox and not yet delivered: each arrived as another session's message and cost
    a turn (card 0167, #494). Now the founder's, where the turn ends. Every other note stays."""
    from . import inbox

    try:
        boxes = sorted(store.tier_b(ctx, inbox.DIRNAME).glob("*.json"))
    except OSError:
        return ""
    dropped = 0
    for box in boxes:
        with contextlib.suppress(Exception):
            dropped += _drop_queued_card_lines(box)
    return f"{dropped} queued line(s) naming the card that holds a session's files dropped" \
        if dropped else ""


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
    if not drop_untracked(ctx.worktree_root, [store.tier_a(ctx, evidence.RED_SUITE_FILE)]):
        return ""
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
    if not drop_untracked(ctx.worktree_root, [store.tier_a(ctx, evidence.RED_SUITE_FILE)]):
        return ""
    suite = f" in {entry['path']}" if entry.get("path") else ""
    return (f"dropped the red-suite record of the gate's pytest{suite}: every test that broke "
            "had lost its connection to a server, so the run never reached the code")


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
    if not drop_untracked(ctx.worktree_root, [store.tier_a(ctx, evidence.RED_SUITE_FILE)]):
        return ""
    return (f"dropped the red-suite record for `{' '.join(entry.get('command') or [])}` — its "
            "`needs-pytest` guard stopped it before any test ran")


def _scrub_what_a_failing_suite_printed(ctx: GitContext) -> str:
    """Credentials a failing suite printed, already written where the gate records failures.

    Until 1.69.0 the end of a failing run's output went unscrubbed into the red-suite record and
    the open item — a DSN carrying a production password among them, in files under `.claude/`
    that are untracked and not ignored. The gate scrubs before it writes now; this scrubs what it
    wrote before, and changes nothing else in those files. The unverified finish's attempt and
    marker it scrubbed too are deleted whole since card 0104 (`_take_out_what_card_0104_cut`).
    """
    from . import board

    fixed = _scrub_red_record(ctx) + _scrub_field(store.tier_b(ctx, board.OPEN_ITEMS_FILE), "text")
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


def _unpin_the_status_line(_ctx: GitContext) -> str:
    """The status line of ours an earlier version wrote as the path into its version directory.

    Nothing rewrote it when an update came, and once the CLI's cleanup deleted that directory the
    status line showed nothing (issue #492). Rewritten in `~/.claude/settings.json` to the
    command `limits.command` writes, which runs the newest copy at each call; the founder's own
    status line is never touched. Like 0031 it belongs to no repository, so whichever clone
    starts first after the upgrade repairs it.
    """
    from . import limits

    unpinned = limits.unpin()
    return f"the status line now runs whichever version is installed: {unpinned}" if unpinned else ""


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
    from .hookio import is_a_git_dir

    said = []
    for above in hostos.resolve(ctx.worktree_root).parents:
        dot_git = above / ".git"
        ours = dot_git / store.TIER_B_DIRNAME
        if not hostos.is_dir(dot_git) or is_a_git_dir(dot_git) or not hostos.is_dir(ours):
            continue
        hostos.remove_tree(ours)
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
    wrote its own words right beside it (the `…` of `sessions.TRUNCATED` is cp1251 byte 0x85,
    which no UTF-8 takes there), and `strip_control` dropped the half of a capital Р or Э
    that cp1251 shows as unprintable. A byte no UTF-8 takes stays the character it was; a D0
    with its second byte gone gets one back. Russian written right is told from a reading by
    count: its cp1251 bytes are almost never UTF-8, while a reading decodes nearly whole, so
    it is taken only where at most one byte in five stays as it was. A statement or title cut
    inside a character loses that half, before `sessions.TRUNCATED` where the plugin added it.
    """
    import codecs

    from .sessions import TRUNCATED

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


# The switches of refusals decision 0144 deleted, and the state they kept: the drift the Stop gate
# had given up on, by session.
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
    for key in sorted(config.RETIRED_KEYS):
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


# What decision 0143 cut left behind: the files only the stage probe, the skill check, the fuse and
# the auto-mode notice read, the config keys only the stage and the clean re-run read, the ratchet's
# markers and the cards the skill check filed. Nothing reads any of them now.
_CUT_TIER_B = ("stage-signals.json", "skill-findings.json", "skill-notices.json", "fuse.json",
               "auto-mode-denials.json")
_CUT_STAGE_DIR = "stage"
_CUT_CARDS_FROM = "skillcheck"


def _take_out_what_the_cut_features_left(ctx: GitContext) -> str:
    """The state of the stage, the skill check, the fuse and the auto-mode notice, taken out.

    Tier B by name; the stage markers git does not track from every tree (`drop_untracked`); the
    skill check's unclaimed cards to `withdrawn/`. Its two config keys are `config.RETIRED_KEYS`.
    """
    from . import plan

    files = [path for path in (store.tier_b(ctx, name) for name in _CUT_TIER_B) if hostos.is_file(path)]
    for path in files:
        path.unlink()
    markers = sum(drop_untracked(root, [root / store.TIER_A_DIRNAME / _CUT_STAGE_DIR])
                  for root in _trees_of(ctx))
    taken = plan.withdraw_filed(ctx, _CUT_CARDS_FROM, lambda _card: True)
    said = [f"{len(files)} file(s) of features cut by decision 0143 removed" if files else "",
            f"{markers} stage marker(s) removed" if markers else "",
            f"{len(taken)} card(s) the skill check filed withdrawn" if taken else ""]
    return "; ".join(part for part in said if part)


def _let_go_of_the_cut_gates(ctx: GitContext) -> str:
    """What the gates decision 0145 deleted left behind: each loop's record of the scoped rules it
    had loaded (`rules-in-context/`), which nothing reads now. Their switches in `config.json`
    are `config.RETIRED_KEYS`."""
    said = []
    loaded = store.tier_b(ctx, "rules-in-context")
    if hostos.is_dir(loaded):
        hostos.remove_tree(loaded)
        said.append("dropped the record of which scoped rules each loop had loaded")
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
    with no statement; a kept message that was only the block goes. Running it again finds
    nothing.
    """
    from . import verbatim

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
        if card.source == plan.FROM_THE_FOUNDER and title != card.title:
            plan.amend(ctx, card.id, title=title)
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


def _take_out_what_card_0104_cut(ctx: GitContext) -> str:
    """Card 0104: a Stop that proves nothing writes nothing, no report on the disk is read as a
    run, and no decision is drafted from the founder's corrections. What each wrote goes: the
    attempts the Stop gate filed for a finish it could not prove, where no commit holds them (a
    committed one stays, and `attempts.load_all` no longer reads it); `unverified.jsonl` and the
    board's `unverified-*` items, which no merge reads (decision 0144); the drafts' inbox.
    `artifact_globs` is `config.RETIRED_KEYS`."""
    attempts = _remove_unproven_attempts(ctx)
    gone = _remove_tier_b(ctx, ("unverified.jsonl", "decision-inbox.jsonl", "decision-inbox.jsonl.lock"))
    dropped = _drop_unproven_items(ctx)
    said = [f"{attempts} uncommitted unproven-finish attempt(s) removed" if attempts else "",
            f"removed {', '.join(gone)}" if gone else "",
            f"{dropped} unverified board item(s) dropped" if dropped else ""]
    return "; ".join(part for part in said if part)


def _remove_unproven_attempts(ctx: GitContext) -> int:
    """Delete, in every tree, the attempts the Stop gate filed for a finish it could not prove
    that git does not track. A tracked one is the founder's committed history, never rewritten
    here (#254)."""
    from . import attempts, gitpolicy

    folder = f"{store.TIER_A_DIRNAME}/{attempts.ATTEMPTS_DIR}/"
    filed = [root / name for root in gitpolicy.working_trees(ctx)
             for name in _git_out(root, ["ls-files", "-z", "--others", "--", folder]).split("\0")
             if name.endswith(".md")]
    filed = [path for path in filed if attempts.unproven(path)]
    for path in filed:
        path.unlink()
    return len(filed)


def _remove_tier_b(ctx: GitContext, names: tuple[str, ...]) -> list[str]:
    """Delete these Tier B files where they are; the names of those that were."""
    found = [path for path in (store.tier_b(ctx, name) for name in names) if hostos.is_file(path)]
    for path in found:
        path.unlink()
    return [path.name for path in found]


def _drop_unproven_items(ctx: GitContext) -> int:
    """Rewrite the board's open items without the `unverified-*` ones; how many went."""
    from . import board

    items = store.tier_b(ctx, board.OPEN_ITEMS_FILE)
    rows = store.read_jsonl(items)
    kept = [row for row in rows
            if not (isinstance(row, dict) and str(row.get("id") or "").startswith("unverified-"))]
    if len(kept) != len(rows):
        store.rewrite_jsonl(items, kept)
    return len(rows) - len(kept)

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


# --------------------------------------------------------------------------- card 0113
# Up to 2.29.4 a doctor run on Windows left its `claude-bp-doctor-*` directory in %TEMP% (git's
# read-only loose objects refused `shutil.rmtree`), and four of its checks started the `python3`
# on PATH: the Python install manager's alias there, which installed a CPython into the fixture and
# registered it in the founder's real HKCU and Start menu. The files went with the fixture, the
# registrations stayed, and `py --version` failed on the newest one. Machine state, not Tier B:
# found by name and age, so once one repository's upgrade has taken them the rest find nothing.

# A directory younger than this may be a doctor running now; a Windows run took about 3 minutes.
_DOCTOR_LEFT_AFTER = 3600
# Card 0126: this repository's own test runs up to 2.29.4 left theirs there on Windows the same way
# (`shutil.rmtree(..., ignore_errors=True)` in tests/), and the sandbox home `tests/helpers.py`
# makes per process was never removed: 22,613 `-test-`, 182 `-home-` and 20 `-installer-` in
# the founder's %TEMP% on 03.12. Each prefix a test gave `tempfile.mkdtemp` directly in the temp
# directory at 2.29.4 (grep), with the eight characters mkdtemp adds. Not `founder-` nor
# `one-classifier-`: names another program may use.
_TEST_RUNS_PREFIXES = tuple(
    [f"claude-bestpractice-{made}-" for made in (
        "test", "home", "kept", "anywhere", "outcome", "cli", "installer", "hostos", "lock", "doctor-home",
        "psql", "nopsql", "release", "spawns", "manifests", "origin", "gh")]
    + [f"claude-bp-{made}-" for made in ("pyproject", "cli")])
# Removing those folders runs inside session-start, which Claude Code kills at 30 s (hooks.json),
# and on Windows each read-only file costs a refusal, a chmod and a retry: 22,815 folders of ~150k
# files are many starts' work. Each start removes for this long, then leaves the step pending.
_TEMP_DIRS_BUDGET = 8.0
_clock = time.monotonic
# A path the doctor's run made: one of its directories is `claude-bp-doctor-<random>`.
_A_DOCTORS_PATH = re.compile(r"(?:^|[\\/])claude-bp-doctor-[^\\/]+", re.IGNORECASE)
_PEP514 = r"Software\Python"
_UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


def _take_out_what_the_doctor_left(_ctx: GitContext) -> str:
    """Card 0113: what doctor runs up to 2.29.4 left on this machine, whichever repository's
    upgrade runs it. Every `claude-bp-doctor-*` directory directly in the temp directory untouched
    for an hour; on Windows, in HKCU only, each Python whose PEP 514 `InstallPath` and each
    Installed-apps entry whose `InstallLocation` or `DisplayIcon` names such a directory, and
    the Start-menu shortcuts into one. Nothing else: every other Python, app and shortcut stays.
    Card 0126: on Windows, the directories this repository's test runs left there too. The
    registry and the Start menu first, as they are cheap; the folders until `_TEMP_DIRS_BUDGET` is
    spent, and then `Unfinished`, so the next session start goes on with them."""
    windows = hostos.windows()
    said = _the_doctors_registrations() if windows else []
    deadline = _clock() + _TEMP_DIRS_BUDGET
    patterns = {"doctor": ("claude-bp-doctor-*",)}
    if windows:
        patterns["test"] = tuple(f"{prefix}{'?' * 8}" for prefix in _TEST_RUNS_PREFIXES)
    for who, names in patterns.items():
        left, finished = _aged_temp_dirs(names, deadline)
        if left:
            said.append(f"removed {left} temp director{'y' if left == 1 else 'ies'} earlier {who} runs left")
        if not finished:
            raise Unfinished("; ".join([*said, "the rest of the temp directory waits for the next start"]))
    return "; ".join(said)


def _take_out_the_sessions_rule_probes_left(_ctx: GitContext) -> str:
    """Card 0180: every session an earlier `claude-bp rules --probe` left in `<config>/projects/*/`,
    whichever repository's upgrade runs it: each stayed in the VS Code extension's Sessions list as
    the founder's own. Only what `rulescope.probe_sessions_left` names, with its folder; nothing else."""
    from . import rulescope

    left = rulescope.probe_sessions_left()
    for transcript in left:
        rulescope.remove_transcript(transcript)
    return (f"removed {len(left)} session(s) earlier `claude-bp rules --probe` runs left in Claude "
            "Code's session list") if left else ""


def _take_out_the_sessions_the_checkups_left(_ctx: GitContext) -> str:
    """Card 0218: every session this repository's own live checks (`make checkup`,
    `tools/capture_payloads.py`) left in `<config>/projects/*/` before they removed their own: 112 of
    the 114 headless chats in the founder's Sessions list in 30 days. Only what
    `rulescope.checkup_sessions_left` names, with its folder; nothing else."""
    from . import rulescope

    left = rulescope.checkup_sessions_left()
    for transcript in left:
        rulescope.remove_transcript(transcript)
    return (f"removed {len(left)} session(s) earlier live checks of this plugin left in Claude "
            "Code's session list") if left else ""


def _keep_each_word_by_its_chat(ctx: GitContext) -> str:
    """Card 0241, decision 0201: a `+merge`, `+release` or `+migration` an older version kept for
    the clone (`config.ANY_CHAT`) is taken out, since no chat may spend it now, and the pool of
    pull requests the founder's words named lets go of those recorded merged. Tier B only."""
    from . import config, pullrequest

    words = [key for key in config.CHATS_WORDS
             if config.drop_tokens(ctx, key, {config.ANY_CHAT})]
    merged = pullrequest.take_merged_off_the_pool(ctx)
    said = ([f"forgot the clone-wide {', '.join(words)} no chat held"] if words else []) \
        + ([f"took {merged} merged pull request(s) off the founder's word"] if merged else [])
    return "; ".join(said)


def _hide_the_checkpoints(ctx: GitContext) -> str:
    """Card 0131: the rule that keeps the compaction checkpoints out of `git status`, written into
    this clone's `.git/info/exclude` as `worktree.hide` writes it for a new clone. A git-dir
    file of this clone's, never a committed one; nothing else in it changes."""
    from . import worktree

    exclude = ctx.common_dir / "info" / "exclude"
    rule = worktree.CHECKPOINTS_EXCLUDE

    def held() -> bool:
        try:
            body = exclude.read_text(encoding="utf-8") if hostos.exists(exclude) else ""
        except (OSError, UnicodeDecodeError):
            return False
        return rule in {line.strip() for line in body.splitlines()}

    if held() or not worktree.hide(ctx) or not held():
        return ""
    return f"the compaction checkpoints are kept out of git status ({rule} in .git/info/exclude)"


def _the_doctors_registrations() -> list[str]:
    """Card 0113, on Windows: the Python, Installed-apps entries and Start-menu shortcuts a doctor
    run's Python install left in HKCU and the Start menu, taken out, said."""
    said = []
    try:
        import winreg
    except ImportError:
        winreg = None
    pythons = _unregister(winreg, _pep514_tags, ("", "ExecutablePath", "WindowedExecutablePath"))
    if pythons:
        said.append(f"unregistered Python {', '.join(pythons)} a doctor run installed (py --list)")
    apps = _unregister(winreg, _uninstall_entries, ("InstallLocation", "DisplayIcon"))
    if apps:
        said.append(f"took {', '.join(apps)} out of Installed apps")
    shortcuts = _the_doctors_shortcuts()
    if shortcuts:
        said.append(f"removed {shortcuts} Start-menu shortcut(s) into a doctor's directory")
    return said


def _aged_temp_dirs(patterns: tuple[str, ...], deadline: float) -> tuple[int, bool]:
    """How many directories directly in the temp directory named by one of `patterns`, untouched
    for `_DOCTOR_LEFT_AFTER`, were removed, and whether all were looked at before `deadline`
    (`_clock`). The directory is listed once: 22,000 entries on the founder's Windows."""
    import fnmatch
    import os
    import tempfile

    temp = Path(tempfile.gettempdir())
    try:
        names = os.listdir(temp)
    except OSError:
        return 0, True
    gone = 0
    for name in sorted({name for pattern in patterns for name in fnmatch.filter(names, pattern)}):
        if _clock() >= deadline:
            return gone, False
        entry = temp / name
        if not _left_an_hour_ago(entry):
            continue
        hostos.remove_tree(entry)
        gone += 0 if os.path.lexists(entry) else 1
    return gone, True


def _left_an_hour_ago(entry: Path) -> bool:
    """A real directory (not a link to one) whose own and whose entries' last change is older
    than `_DOCTOR_LEFT_AFTER`: a run that may still be going is younger."""
    import os

    if hostos.is_symlink(entry) or not hostos.is_dir(entry):
        return False
    try:
        touched = max([entry.stat().st_mtime, *(os.lstat(child).st_mtime for child in os.scandir(entry))])
    except OSError:
        return False
    return time.time() - touched >= _DOCTOR_LEFT_AFTER


def _pep514_tags(winreg) -> list[tuple[str, str, str]]:
    """Each Python registered under HKCU (PEP 514): its key, where its paths are read, its tag."""
    found = []
    for company in _subkeys(winreg, _PEP514):
        for tag in _subkeys(winreg, rf"{_PEP514}\{company}"):
            key = rf"{_PEP514}\{company}\{tag}"
            found.append((key, rf"{key}\InstallPath", tag))
    return found


def _uninstall_entries(winreg) -> list[tuple[str, str, str]]:
    """Each Installed-apps entry under HKCU: its key, which holds its paths too, and its name."""
    return [(rf"{_UNINSTALL}\{app}", rf"{_UNINSTALL}\{app}", app) for app in _subkeys(winreg, _UNINSTALL)]


def _unregister(winreg, entries, names: tuple[str, ...]) -> list[str]:
    """Each HKCU key `entries` lists whose values `names` name a doctor's directory, deleted
    with its subkeys: the name of each that went. `winreg` is imported by the caller at the
    call, never at module level: a test stands its own in, and nothing reads the registry off
    Windows."""
    if winreg is None:
        return []
    gone = []
    for key, holder, name in entries(winreg):
        named = _values(winreg, holder, names)
        if any(_A_DOCTORS_PATH.search(value) for value in named) and _delete_tree(winreg, key):
            gone.append(name)
    return gone


def _subkeys(winreg, path: str) -> list[str]:
    """The names of the subkeys of HKCU's `path`; none where it cannot be read."""
    names: list[str] = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            while True:
                try:
                    names.append(winreg.EnumKey(key, len(names)))
                except OSError:
                    return names
    except OSError:
        return names


def _values(winreg, path: str, names: tuple[str, ...]) -> list[str]:
    """The string values `names` of HKCU's `path` that are there ("" is the default value)."""
    found = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            for name in names:
                try:
                    value = winreg.QueryValueEx(key, name)[0]
                except OSError:
                    continue
                found += [value] if isinstance(value, str) else []
    except OSError:
        return found
    return found


def _delete_tree(winreg, path: str) -> bool:
    """HKCU's `path` and every key under it, children first: `DeleteKey` refuses a key that
    has subkeys. Whether it is gone. Walked, not recursed: each key is listed after its parent."""
    keys, waiting = [], [path]
    while waiting:
        key = waiting.pop()
        keys.append(key)
        waiting.extend(rf"{key}\{child}" for child in _subkeys(winreg, key))
    for key in reversed(keys):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            continue
        except OSError:
            return False
    return True


def _the_doctors_shortcuts() -> int:
    """The shortcuts under the Start menu's `Python` folder into a doctor's directory, removed,
    and `Python` itself when that emptied it."""
    import os

    appdata = os.environ.get("APPDATA", "")
    python = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Python"
    if not appdata or not hostos.is_dir(python):
        return 0
    gone = _shortcuts_out_of(python, whole=False)
    for folder in sorted(p for p in python.iterdir() if hostos.is_dir(p)):
        gone += _shortcuts_out_of(folder, whole=True)
    if gone and not any(python.iterdir()):
        python.rmdir()
    return gone


def _shortcuts_out_of(folder: Path, whole: bool) -> int:
    """The `.lnk` files in `folder` into a doctor's directory, removed: a `.lnk` holds its target
    in ANSI and again in UTF-16-LE, so both are searched. `whole`: a folder that lost one and
    holds no shortcut to a program after it (only a documentation link and the install
    manager's `pymanager.ini`) goes whole."""
    taken = 0
    for shortcut in sorted(folder.glob("*.lnk")):
        if _A_DOCTORS_PATH.search(_shortcut_text(shortcut)):
            hostos.unlink(shortcut)
            taken += 1
    if taken and whole and not any(".exe" in _shortcut_text(left).lower() for left in folder.glob("*.lnk")):
        hostos.remove_tree(folder)
    return taken


def _shortcut_text(path: Path) -> str:
    """What a `.lnk` says, its ANSI and its UTF-16-LE strings both, as one text to search. A
    UTF-16 string may start at an odd offset, so it is decoded from both."""
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    return "\n".join((raw.decode("latin-1"), raw.decode("utf-16-le", errors="replace"),
                      raw[1:].decode("utf-16-le", errors="replace")))


_REPAIRS = {
    "0001-task-paths": (1, _backfill_task_paths),
    "0002-quarantine-unreadable": (1, _quarantine_unreadable_state),
    "0003-absorb-scratch-todos": (1, _absorb_scratch_todos),
    "0005-trees-into-the-no-prompt-zone": (3, _move_trees_into_the_no_prompt_zone),
    "0011-close-shipped-cards": (1, _close_cards_whose_work_shipped),
    "0012-carry-worktree-tasks-home": (1, _carry_this_worktrees_tasks_home),
    "0013-restage-ledger-moves": (1, _restage_ledger_moves_git_lost),
    "0014-reconcile-ledger-copies": (1, _reconcile_scattered_ledger_copies),
    "0015-untrack-the-ledger": (2, _untrack_the_ledger),
    "0017-finish-removals-done-by-hand": (1, _finish_removals_done_by_hand),
    "0019-put-back-a-config-set-aside": (1, _put_back_a_config_set_aside),
    "0020-push-gate-out-of-shared-hooks": (1, _take_the_push_gate_out_of_shared_hooks),
    "0021-drop-the-hook-under-a-literal-tilde": (1, _drop_the_hook_under_a_literal_tilde),
    "0022-unchain-a-hook-that-calls-itself": (1, _unchain_a_hook_that_calls_itself),
    "0023-drop-an-empty-quarantine-block": (1, _drop_an_empty_quarantine_block),
    "0025-carry-checkpoints-out-of-trees": (1, _carry_checkpoints_out_of_trees),
    "0026-forget-a-red-suite-that-never-ran": (1, _forget_a_red_suite_that_never_ran),
    # Revision 3 of 0027 and 0030, 2 of 0062: run again with the known formats vendored from
    # gitleaks (decision 0142), which take keys the old list of ten formats let through:
    # `glpat-`, `npm_`, `hf_`, `dop_v1_`, `SG.`, `xoxe-`, a webhook URL and the rest.
    "0027-scrub-what-a-failing-suite-printed": (3, _scrub_what_a_failing_suite_printed),
    "0030-scrub-captured-secrets": (3, _scrub_what_was_captured_with_a_secret_in_it),
    "0031-quote-the-status-line": (1, _quote_the_status_line),
    "0032-restore-cards-a-pull-took": (1, _restore_cards_a_pull_took),
    "0033-let-a-run-as-configured-clear-a-red-suite": (1, _let_a_run_as_configured_clear_a_red_suite),
    "0034-take-the-goal-command-off-a-statement": (1, _take_the_goal_command_off_a_statement),
    "0037-begin-the-log-of-the-founders-words": (1, _begin_the_log_of_the_founders_words),
    "0038-unstage-what-another-tree-staged": (1, _unstage_what_another_tree_staged),
    "0040-name-who-paused-a-card": (1, _name_who_paused_a_card),
    "0041-forget-a-red-suite-the-pytest-guard-left": (1, _forget_a_red_suite_the_pytest_guard_left),
    "0044-forget-a-red-suite-of-lost-connections": (2, _forget_a_red_suite_of_lost_connections),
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
    "0062-scrub-the-founders-kept-words-again": (2, _scrub_the_founders_kept_words),
    "0064-take-out-what-the-cut-features-left": (1, _take_out_what_the_cut_features_left),
    "0065-clear-what-the-stop-refusals-left": (1, _clear_what_the_stop_refusals_left),
    "0066-let-go-of-the-cut-gates": (1, _let_go_of_the_cut_gates),
    "0068-take-harness-blocks-off-the-founders-words":
        (1, _take_harness_blocks_off_the_founders_words),
    "0072-take-out-what-card-0104-cut": (1, _take_out_what_card_0104_cut),
    "0073-let-go-of-the-commit-review": (1, _let_go_of_the_commit_review),
    "0074-let-go-of-the-task-map": (1, _let_go_of_the_task_map),
    "0075-open-again-what-github-has-open": (1, _reopen_pull_requests_github_has_open),
    "0076-take-out-what-the-doctor-left": (2, _take_out_what_the_doctor_left),
    "0077-hide-the-checkpoints": (1, _hide_the_checkpoints),
    "0078-unpin-the-status-line": (1, _unpin_the_status_line),
    "0079-drop-the-green-record-from-before-1-5": (1, _drop_the_green_record_from_before_1_5),
    "0080-drop-the-queued-lines-of-what-a-card-names":
        (1, _drop_the_queued_lines_of_what_a_card_names),
    "0081-put-back-attempts-0046-took": (1, _put_back_attempts_0046_took),
    "0082-take-out-the-sessions-rule-probes-left": (1, _take_out_the_sessions_rule_probes_left),
    "0083-keep-the-heads-of-merged-pull-requests": (1, _keep_the_heads_of_merged_pull_requests),
    "0084-take-out-the-sessions-the-checkups-left": (1, _take_out_the_sessions_the_checkups_left),
    "0085-keep-each-word-by-its-chat": (1, _keep_each_word_by_its_chat),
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
