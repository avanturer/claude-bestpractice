"""The work ledger: what is done, what is in flight, what is next.

One file per task, lifecycle encoded in the DIRECTORY, so a state transition is
`git mv` and N parallel sessions produce N distinct git adds and never a conflict.

    .claude/claude-bestpractice/plan/next/0007-export-csv.md
    .claude/claude-bestpractice/plan/doing/0004-fix-billing.md
    .claude/claude-bestpractice/plan/done/0001-scaffold.md

This is the shape four independent codebases converged on, and the single-blob
alternative is the one that provably breaks: five worktrees against one tasks.json
produce five overlapping hunks in the same JSON object and five identical generated
ids. The directory version produces five different filenames and five clean adds.

Claiming is what makes parallel work safe. A task in `doing/` carries the session that
owns it; a session that dies has its claims released by the reaper, so nothing stays
"in progress" forever — which is the state every surveyed tool leaves behind.

Ids are allocated against the union of every sibling worktree's files, not just this
one, because same-repository worktrees share the id namespace before their files are
ever committed.
"""

from __future__ import annotations

import calendar
import contextlib
import hashlib
import posixpath
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import hostos, store
from .gitctx import GitContext

PLAN_DIR = "plan"
NEXT, DOING, DONE = "next", "doing", "done"
# A fourth state, because "stopped and waiting on something" is not "queued". A task in
# `next` says pick me up; the same task blocked on a decision, an API key or somebody
# else's merge says the opposite, and conflating them sends session after session at work
# that cannot move. The blocker is mandatory for the same reason a handoff is: a pause
# nobody can lift is a task that has quietly left the ledger.
PAUSED = "paused"
STATES = (NEXT, DOING, PAUSED, DONE)

# Off the board and still on the disk: a card a founder's message opened that no work
# followed (`withdraw_unplanned`, #256). Kept rather than deleted, so its number is never
# handed to another card — a session may have been told "claim 0123" about it — and so
# moving the file back is all it takes to undo.
WITHDRAWN = "withdrawn"

MAX_TITLE_CHARS = 120
# Far past any handoff, so that what it bounds is the history the plugin appends move by move:
# at 2,000 the spec a planner wrote from the founder's words lost its middle on the next move
# (decision 0119). The board shows no body, so none of it is paid for there. As long as the
# longest message of the founder's that `verbatim` keeps.
MAX_BODY_CHARS = 20_000

# Past `MAX_BODY_CHARS` a card's body loses its middle. The head is the handoff a session wrote;
# the tail is the history the plugin appends — a reopen, a delivery in part, the agents a pause
# stopped — and cutting the end, as every move did, dropped the newest line first (#307).
KEPT_HISTORY_CHARS = 700
CUT = "\n[...]\n"

# What a card says when nobody said anything. Named rather than spelled out twice, because
# a reader that asks "has this card been written to?" has to compare against it — and a
# literal in two files drifts the moment one of them is reworded, leaving that reader
# quietly answering yes for every card ever filed.
NO_DETAIL = "(no detail)"

# The front-matter key naming the session a founder's message opened a card for.
OPENED_BY = "opened_by"

# The front-matter key naming the session that paused a card, kept only while it is paused.
PAUSED_BY = "paused_by"

# The front-matter key holding what a reopened card's files were when it was reopened: one
# fingerprint per place they were read from (`reopen`). Kept until the card is closed again.
REOPENED_OVER = "reopened_over"

# The front-matter key holding the files a session wrote under a card that its `paths` do not
# name (`note_written`). Beside them, never in them: `paths` is what the drift gate measures
# against and what a delivery closes the card by.
ALSO_WROTE = "also_wrote"


@dataclass
class Task:
    id: str
    title: str
    state: str
    path: Path
    owner: str = ""
    branch: str = ""
    # What has to become true for this to be finishable, and what is stopping it now.
    # Neither is decoration: a task with no `done_when` is closed on the model's own
    # judgement, which is the assertion decision 0002 refuses everywhere else; a pause
    # with no `blocker` cannot be resumed by anyone who was not in the room.
    done_when: str = ""
    blocker: str = ""
    created_at: str = ""
    updated_at: str = ""
    body: str = ""
    # The files the next session has to open. A task parked without them is a title and a
    # good intention: whoever picks it up spends their first ten minutes rediscovering
    # what the session that parked it already knew.
    paths: list[str] = field(default_factory=list)
    # The document this task was migrated out of, when it was. Without it "has this
    # registry been brought across?" is a question only a human can answer by reading
    # both — which is the question the whole migration has to answer mechanically.
    source: str = ""
    # How this task relates to the others. A research session routinely produces work
    # that is not independent: B is wrong until A lands, or two changes individually swing
    # the result the wrong way and only mean something shipped together. None of it was
    # expressible, so it went into a markdown section and was hoped to be read — the same
    # failure the ledger exists to end, one level up (#104).
    after: list[str] = field(default_factory=list)
    together: list[str] = field(default_factory=list)
    # Empty when the task file is in THIS checkout. The sibling's directory name
    # otherwise, so the board can say where the work actually is.
    worktree: str = ""
    # The harness session whose founder's message opened this card — the one session whose
    # later messages may retitle it while it sits unclaimed. Empty on every other card.
    opened_by: str = ""
    # The session that paused this card, while it is paused. A pause hands the work back,
    # so the owner goes; this is what still says whose turn ended on it (#264).
    paused_by: str = ""
    # What its files held when the card was reopened, until it is closed again: a delivery of
    # nothing newer is the work it was reopened over, and closes nothing (#307).
    reopened_over: list[str] = field(default_factory=list)
    # The files written under this card that `paths` does not name, so the card says every file
    # it is changing to the siblings reading it (`note_written`).
    also_wrote: list[str] = field(default_factory=list)

    @property
    def number(self) -> int:
        return int(self.id) if self.id.isdigit() else 0


def plan_dir(ctx: GitContext, state: str = "") -> Path:
    """Where a NEW task file is created: the main checkout, whichever tree is asking.

    The board is one board per project, and it was one board per WORKTREE. Reading has
    unioned the siblings since #123, so a task added in a worktree could be listed from
    anywhere — but the file existed in that worktree and nowhere else, so `git worktree
    remove` destroyed it. Measured on a fixture: listed from the main checkout before the
    removal, gone from every tree after it. Fourteen tasks were nearly lost that way, and
    were kept only by `git add -f` by hand (#200).

    Committing does not save them either in the repository that reported this: a global
    ignore rule covers `.claude/claude-bestpractice/`, which the plugin's own health line
    already reports, so the files were never staged and the worktree was their only copy.

    The main checkout is the one tree in a clone that outlives every other, which is why
    it is where the ledger lives. Transitions still happen where the FILE is — `_move`
    follows it — so a task already sitting in a worktree keeps working, and the repair
    carries it over on the next session start there.

    Never fails an `add`: a clone whose trees cannot be listed falls back to this one,
    because a task written somewhere awkward is recoverable and a task refused is not.
    """
    from . import worktree

    try:
        root = worktree.main_checkout(ctx)
    except Exception:  # noqa: BLE001 - an unlistable clone still has to accept a task
        root = ctx.worktree_root
    base = root.joinpath(store.TIER_A_DIRNAME, PLAN_DIR)
    return base / state if state else base


def named_for(ctx: GitContext, path: Path) -> str:
    """How to name a ledger file to somebody standing in THIS worktree.

    Relative while the file is under the tree the session is in, which is every repository
    with no worktrees and so nearly every line this ever prints. Absolute once the ledger
    root and the session's tree are two different directories, because that is the case
    where a relative path is a pointer to nowhere: `add` from a worktree returned
    `.claude/claude-bestpractice/plan/next/0241-….md`, and no such file exists in the tree
    the reader is standing in.

    It crashed rather than misleading — `relative_to` raises on a path outside the root —
    which is how #202 was found one release after `plan_dir` moved the ledger into the main
    checkout (#200). The traceback came AFTER the file was written and the id was printed,
    so the task existed and the command still failed; a caller that only wants to name a
    file it just wrote should never be able to fail at all.
    """
    try:
        return path.relative_to(ctx.worktree_root).as_posix()
    except ValueError:
        return str(path)


# The closing delimiter is a LINE of three dashes and nothing else. The front matter was cut
# at the first three dashes ANYWHERE, so a card titled "Split parser --- phase 2" read back
# as "Split parser", every key after the title became its handoff note, and `claim` refused
# it for want of the plan it carried. A founder's sentence with a dash run in it did the same
# to the card their message opened: it lost `source`, and their next message filed another.
_DELIMITER = re.compile(r"^---[ \t]*\r?$", re.M)


def _frontmatter(text: str) -> tuple[dict[str, str], str]:
    opening, newline, rest = text.partition("\n")
    if opening.rstrip() != "---" or not newline:
        return {}, text
    closing = _DELIMITER.search(rest)
    if closing is None:
        return {}, text
    meta: dict[str, str] = {}
    for line in rest[:closing.start()].splitlines():
        if ":" in line and not line.startswith((" ", "\t")):
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
    return meta, rest[closing.end():].strip()


def _load(path: Path, state: str) -> Task | None:
    # `replace`, here and wherever a card is read: one card saved in cp1251 raised
    # UnicodeDecodeError out of every reader, so every write in every session was refused
    # with a message naming neither the file nor a way out. A garbled title still says
    # which card, who holds it and on what files; a traceback says nothing.
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    meta, body = _frontmatter(text)
    return Task(
        id=path.name.split("-", 1)[0],
        title=meta.get("title", path.stem),
        state=state,
        path=path,
        owner=meta.get("owner", ""),
        branch=meta.get("branch", ""),
        created_at=meta.get("created_at", ""),
        updated_at=meta.get("updated_at", ""),
        body=body,
        # Absent in every task written before this field existed, which is what `migrate`
        # backfills. Missing must read as "none named", never as a load failure.
        paths=[p.strip() for p in meta.get("paths", "").split(",") if p.strip()],
        source=meta.get("source", ""),
        done_when=meta.get("done_when", ""),
        blocker=meta.get("blocker", ""),
        after=_ids(meta.get("after", "")),
        together=_ids(meta.get("with", "")),
        opened_by=meta.get(OPENED_BY, ""),
        paused_by=meta.get(PAUSED_BY, ""),
        reopened_over=_listed(meta.get(REOPENED_OVER, "")),
        also_wrote=_listed(meta.get(ALSO_WROTE, "")),
    )


def _listed(raw: str) -> list[str]:
    """A comma-separated front-matter field as its items, empty ones dropped."""
    return [item.strip() for item in raw.split(",") if item.strip()]


def _ids(raw: str) -> list[str]:
    """Task ids out of a comma-separated field, normalised to how they are filed."""
    return [i.strip().zfill(4) for i in raw.split(",") if i.strip()]


def load_all(ctx: GitContext, state: str = "") -> list[Task]:
    """Every task on this clone, not just this checkout.

    Tier A lives inside the working tree, so each worktree carries its own copy on its
    own branch — which meant the ledger was per-worktree in a product whose whole premise
    is three to eight worktrees at once. A sibling's in-flight task was invisible and
    unclaimable: `claude-bp plan` in one worktree listed one task, the other listed a
    different one, `claim` on a sibling's id said "no task 0002", and the board promised
    coordination while showing none of it. `next_id` already allocated across siblings,
    so the ids were consistent and only the reading was not.

    Deduplicated by FILENAME, keeping the most ADVANCED state. The same task exists in
    several worktrees whenever one branched from another, and the honest answer to "is
    anyone on 0002" is yes if any copy anywhere says doing.

    By filename and not by id, because ids genuinely collide across branches: `next_id`
    allocates against concurrent worktrees, not against a branch cut yesterday, so two
    unrelated tasks created on two branches from the same base are both 0002. Merging
    those branches is clean — different slugs, different filenames — and deduping by id
    would silently drop one of two real tasks on every such merge.
    """
    resolved: list[Task] = []
    for path, name, label in _answering_copies(ctx):
        task = _load(path, name) if not state or name == state else None
        if task:
            task.worktree = label
            resolved.append(task)
    return sorted(resolved, key=lambda t: (STATES.index(t.state), t.id, t.title))


def _answering_copies(ctx: GitContext) -> list[tuple[Path, str, str]]:
    """The copy that speaks for each card, decided on the listing alone: (path, state, tree).

    Always every state, even when one was asked for. Scanning only the requested directory
    cannot see that a sibling has moved the task on, so the dedup never runs: `startable`
    counted a task this worktree had closed, because it looked in `next/` alone and found the
    stale copy (#123). Only the copies that win are read, and only in the state asked for:
    `done/` only grows, and reading every card in it to answer "what is this session holding"
    cost every gated write in one clone 700 files, 561 of them finished.
    """
    best: dict[str, tuple[tuple[int, int], Path, str, str]] = {}
    for root in sibling_worktrees(ctx) or [ctx.worktree_root]:
        label = "" if hostos.resolve(root) == hostos.resolve(ctx.worktree_root) else root.name
        for name, path in _cards_under(root):
            rank = _rank(name, label)
            if path.name not in best or rank > best[path.name][0]:
                best[path.name] = (rank, path, name, label)
    return [(path, name, label) for _, path, name, label in best.values()]


def _cards_under(root: Path, states: tuple[str, ...] = STATES) -> list[tuple[str, Path]]:
    """Every card file in one checkout in `states`, with the state its directory says, unread."""
    out: list[tuple[str, Path]] = []
    for name in states:
        directory = root / store.TIER_A_DIRNAME / PLAN_DIR / name
        if hostos.is_dir(directory):
            out.extend((name, path) for path in sorted(directory.glob("[0-9][0-9][0-9][0-9]-*.md")))
    return out


# Lifecycle order, because a task file only ever moves forward: the copy that has travelled
# furthest is the one that was written last, and that is the truth when copies disagree.
#
# `next` used to outrank `done`, to keep a stale closure from hiding work in flight. The
# cost was the board: closing a task in your own worktree was outvoted by every sibling
# still carrying the old `next` copy, so with ten worktrees ten closed tasks all came back
# as NEXT and stayed there. Reported as a board that cannot be read (#123).
#
# The trade, stated: a task closed by mistake in one tree now hides an active `doing` copy
# in another. That costs the session working on it nothing — it holds its own file — and
# it costs the board one wrong row, against a board that was wrong about everything ever
# closed. A local copy still wins a tie, so a claim acts on a file we own.
#
# `reopen` is the one move back past a closure, and the ranking is why it moves EVERY copy
# under the claim lock: a `done` copy it left in any tree would outrank the reopened card
# and close it again on the next read (#307).
_ADVANCEMENT = {DONE: 4, PAUSED: 3, DOING: 2, NEXT: 1}


def _rank(state: str, label: str) -> tuple[int, int]:
    return (_ADVANCEMENT.get(state, 0), 0 if label else 1)


def sibling_worktrees(ctx: GitContext) -> list[Path]:
    """Every tree a card can be in: each one git lists, main checkout first.

    Where git cannot list them, the two known without it: the main checkout, where the
    ledger lives (decision 0018), and this tree. This answered with none, every caller then
    read this tree alone, and from a linked tree `next_id` handed out a number a card in
    the main checkout already had (decision 0105). A number kept per branch, a decision's or
    an attempt's, cannot be allocated from these two: those ask `gitpolicy.working_trees`.
    """
    from . import worktree
    from .gitctx import GitError, worktree_paths

    try:
        return worktree_paths(ctx)
    except GitError:
        here = hostos.resolve(ctx.worktree_root)
        main = worktree.main_checkout(ctx)
        return [main] if main == here else [main, here]


# Every directory a card file stands in. `withdrawn/` too: its number is never handed out
# again (decision 0027), so it is held as any other card's is.
_EVERY_STATE = (*STATES, WITHDRAWN)


def strays(ctx: GitContext, tree: Path) -> tuple[list[tuple[Path, Path]], list[Path]]:
    """The cards only `tree` holds, which `git worktree remove` takes with its ignored files:
    (each to carry to the main checkout, as where it is and where it goes; each that cannot be,
    because a different card there holds its number).

    Only there: no card in the main checkout has its number. One that has it as the same card,
    by `created_at` or, on a card older than that field, by title, is a copy every transition
    keeps in step. One that has it as another card is a number given twice (decision 0105):
    carried, two cards would answer to one id. Never a file git tracks there: the branch keeps
    it, and moved it is a staged deletion that keeps the tree from being removed (#208).
    """
    from . import worktree

    home = worktree.main_checkout(ctx)
    found = _cards_under(tree, _EVERY_STATE)
    tracked = _tracked_under(tree) if found else set()
    held_home = _cards_under(home, _EVERY_STATE) if found else []
    carry: list[tuple[Path, Path]] = []
    kept: list[Path] = []
    for state, path in found if tracked is not None else []:
        if path.relative_to(tree).as_posix() in tracked:
            continue
        theirs = [held for _state, held in held_home if held.name[:4] == path.name[:4]]
        if not theirs:
            carry.append((path, home / store.TIER_A_DIRNAME / PLAN_DIR / state / path.name))
        elif _identity(path) not in {_identity(held) for held in theirs}:
            kept.append(path)
    return carry, kept


def _identity(path: Path) -> str:
    """What makes two files of one number the same card: when it was made, or its title on a
    card written before cards said when."""
    try:
        meta, _body = _frontmatter(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return ""
    return meta.get("created_at") or f"title:{meta.get('title', '')}"


def _tracked_under(tree: Path) -> set[str] | None:
    """The ledger files git tracks in `tree`, relative to it; None where git cannot say."""
    try:
        listed = subprocess.run(
            ["git", "ls-files", "-z", "--", f"{store.TIER_A_DIRNAME}/{PLAN_DIR}"],
            cwd=str(tree), capture_output=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if listed.returncode != 0:
        return None
    return {name.decode("utf-8", "surrogateescape") for name in listed.stdout.split(b"\0") if name}


def carry_home(ctx: GitContext, tree: Path,
               wait: float = store.LOCK_ACQUIRE_TIMEOUT) -> tuple[int, list[Path]]:
    """Move each card only `tree` holds into the main checkout, before the tree goes. (how many
    moved, the ones still only there: a different card holds their number, or they would not
    move). Whoever removes it: this plugin (`worktree._release`) or git, for a removal the
    session typed (`pre-tool`). Decision 0106.

    Under the claim lock, so no claim is written to a card while it moves; `wait` is how long
    to wait for it, and a lock not had moves nothing. The readers find a card in any tree, and
    a transition follows it wherever it is, so nothing that held it in `tree` loses it.
    """
    try:
        with store.file_lock(store.tier_b(ctx, CLAIM_LOCK), timeout=wait):
            carry, left = strays(ctx, tree)
            moved = 0
            for path, target in carry:
                try:
                    store.ensure_dir(target.parent)
                    hostos.replace(path, target)
                    moved += 1
                except OSError:
                    left.append(path)
    except store.LockTimeout:
        carry, left = strays(ctx, tree)
        return 0, left + [path for path, _target in carry]
    return moved, left


def next_id(ctx: GitContext) -> str:
    """Allocate against every sibling worktree, not just this one.

    Same-repository worktrees share the id namespace before their task files are ever
    committed, so an allocator that only looks locally hands the same number to five
    concurrent sessions.
    """
    highest = 0
    for root in sibling_worktrees(ctx) or [ctx.worktree_root]:
        for state in (*STATES, WITHDRAWN):
            directory = root / store.TIER_A_DIRNAME / PLAN_DIR / state
            if not hostos.is_dir(directory):
                continue
            for path in directory.glob("[0-9][0-9][0-9][0-9]-*.md"):
                head = path.name.split("-", 1)[0]
                if head.isdigit():
                    highest = max(highest, int(head))
    return f"{highest + 1:04d}"


# Six words say what a card is; a length says what a filesystem will take. One long word —
# a pasted hash, a URL with the punctuation stripped out — was a single 300-character
# "word", and `add` died on ENAMETOOLONG with a traceback after allocating the id. Sixty
# is above every slug six ordinary words have produced here, so no name changes because
# of it.
MAX_SLUG_CHARS = 60


def slug(text: str) -> str:
    words = store.ascii_words(text)[:6]
    return "-".join(words)[:MAX_SLUG_CHARS].rstrip("-") or "task"


def _one_line(value: str) -> str:
    """A front-matter value on the single line the reader takes it from.

    The reader takes one key per line, so a newline inside a value ended the value there and
    made the rest into keys of its own: a title reading "Third\\nstate: done" was filed as
    "Third". Split exactly as the reader splits, so no separator it honours survives.
    """
    return " ".join(str(value).splitlines())


def _render(task_id: str, title: str, state: str, owner: str, branch: str, body: str,
            paths: list[str] | None = None, source: str = "",
            done_when: str = "", blocker: str = "", created_at: str = "",
            after: list[str] | None = None, together: list[str] | None = None,
            opened_by: str = "", paused_by: str = "", stamped: str = "",
            reopened_over: list[str] | None = None, also_wrote: list[str] | None = None) -> str:
    """One card file. `stamped` keeps an `updated_at` a rewrite is no move of the card's."""
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    lines = [
        "---",
        f"id: {task_id}",
        f"title: {_one_line(title)[:MAX_TITLE_CHARS]}",
        f"state: {state}",
        f"owner: {_one_line(owner)}",
        f"branch: {_one_line(branch)}",
        f"paths: {_one_line(', '.join(paths or []))}",
        f"source: {_one_line(source)}",
        # Only on the cards they concern, so every other card keeps the shape it always had.
        *_only_if(OPENED_BY, opened_by),
        *_only_if(PAUSED_BY, paused_by),
        *_only_if(REOPENED_OVER, ", ".join(reopened_over or [])),
        *_only_if(ALSO_WROTE, ", ".join(also_wrote or [])),
        f"done_when: {_one_line(done_when)[:MAX_TITLE_CHARS]}",
        f"blocker: {_one_line(blocker)[:MAX_TITLE_CHARS]}",
        f"after: {_one_line(', '.join(after or []))}",
        f"with: {_one_line(', '.join(together or []))}",
        # Preserved across a move. Rewriting it on every transition made every task look
        # created at the moment it was last touched, which is the one thing `created_at`
        # is for.
        f"created_at: {created_at or now}",
        f"updated_at: {stamped or now}",
        "---",
        "",
        _bounded(body) or NO_DETAIL,
        "",
    ]
    return "\n".join(lines)


def _only_if(key: str, value: str) -> list[str]:
    """A front-matter line of `_render` written only on a card it says something about."""
    return [f"{key}: {_one_line(value)}"] if value else []


def _bounded(body: str) -> str:
    """`body` within `MAX_BODY_CHARS`: its head and its newest lines, the middle cut once.

    Cut again, it keeps the head it kept before and moves the window of history on, so the
    card a hundred moves old reads like the one ten moves old: the handoff, then the latest.
    """
    body = body.strip()
    if len(body) <= MAX_BODY_CHARS:
        return body
    head, cut, rest = body.partition(CUT)
    head = head[:MAX_BODY_CHARS - KEPT_HISTORY_CHARS - len(CUT)].rstrip()
    history = rest if cut else body
    tail = history[-KEPT_HISTORY_CHARS:]
    if len(history) > KEPT_HISTORY_CHARS and history[-KEPT_HISTORY_CHARS - 1] != "\n" \
            and "\n" in tail:
        tail = tail.split("\n", 1)[1]
    return f"{head}{CUT}{tail.strip()}"


MIN_HANDOFF_CHARS = 80

# Shorter than a handoff on purpose: a blocker is one fact, not a briefing.
MIN_BLOCKER_CHARS = 12


def handoff_problems(paths: list[str], note: str) -> list[str]:
    """Why this is not yet a handoff somebody else could pick up.

    A parked task is read by a session that was not in the room. It has the title and
    nothing else — not the reasoning, not the files, not what was already ruled out — so
    a thin one costs its reader the whole rediscovery the parking session was trying to
    save. Refusing here is the same trade the evidence gate makes: a moment now against
    an hour later.
    """
    problems = []
    if not paths:
        problems.append("no files named — the next session has nowhere to start")
    if len(" ".join(note.split())) < MIN_HANDOFF_CHARS:
        problems.append(
            f"the note is under {MIN_HANDOFF_CHARS} characters — say what is already known, "
            "what was ruled out, and where it stands"
        )
    return problems


ALLOC_LOCK = "plan-alloc.lock"


FROM_THE_FOUNDER = "the founder's message"


def opened_for(ctx: GitContext, opener: str) -> Task | None:
    """The unclaimed card a founder's message opened for this session, if there is one."""
    if not opener:
        return None
    for task in load_all(ctx, NEXT):
        if task.source == FROM_THE_FOUNDER and task.opened_by == opener:
            return task
    return None


def _untouched(task: Task) -> bool:
    """Is this card exactly as a founder's message opened it — nothing planned, noted or held?"""
    return not (task.paths or task.done_when.strip() or task.owner
                or task.body.strip() not in ("", NO_DETAIL))


def withdraw_filed(ctx: GitContext, source: str, answered) -> list[Task]:
    """Take back the unclaimed cards in `next` that `source` filed and `answered(card)` says
    nothing is owed any longer: off the board, in `withdrawn/` in every tree, still on disk.
    Under the claim lock, so a card claimed meanwhile is not taken from its session."""
    taken: list[Task] = []
    with store.file_lock(store.tier_b(ctx, CLAIM_LOCK)):
        for task in load_all(ctx, NEXT):
            if (task.source == source and not task.owner and answered(task)
                    and _move_every(ctx, task.id, WITHDRAWN) is not None):
                taken.append(task)
                _unfreeze(ctx, task.id)
    return taken


def withdraw_unplanned(ctx: GitContext, opener: str) -> list[Task]:
    """Take back the cards a founder's message opened for this session that no work followed.

    A card opened at the message is a claim about the turn it starts, made before anything
    is known. The turn that followed either planned it — a write demands that, a card
    `update`d and `claim`ed — or it did not, and then the message was a question, a remark,
    or work that has not begun: twenty-one of one board's 156 open cards were «статус»,
    «обнови» and «не в тот чат отправил», and nobody ever closed them (#256). The session's
    statement still says what it is for, and work that comes later is demanded a card
    then, named by the session doing it.

    `opener` is the harness id the message came from, as `open_for` files it. Moved to
    `withdrawn/` in every tree that holds a copy, off the board and still on disk.

    Read and moved under the lock a claim takes. The Stop gate runs once the turn is over
    (decision 0046), beside the session's next step: a card listed here as untouched and
    claimed before it was moved went to `withdrawn/` with its owner on it, since the move
    finds the card by its number wherever it stands.
    """
    if not opener:
        return []
    taken: list[Task] = []
    with store.file_lock(store.tier_b(ctx, CLAIM_LOCK)):
        for task in load_all(ctx, NEXT):
            if (task.source == FROM_THE_FOUNDER and task.opened_by == opener
                    and _untouched(task) and _move_every(ctx, task.id, WITHDRAWN) is not None):
                taken.append(task)
                _unfreeze(ctx, task.id)
    return taken


def open_for(ctx: GitContext, statement: str, session_id: str, opener: str = "") -> Task | None:
    """Put the founder's instruction on the board the moment it arrives. None if one is.

    The demand fired at the first WRITE, so between "the founder gave a task" and "the
    session touched a file" the board said nothing — and every sibling deciding what was
    safe to touch read an empty board while somebody was already working. In practice the
    card got filed because a gate refused, which makes it a description of work already
    done rather than a claim on work about to happen.

    Filed into NEXT and deliberately NOT claimed. Claiming requires `done_when` and the
    paths, and neither is knowable before the session has looked at anything — a card
    guessed at that moment is worse than a late one, which is why `claim` refuses an
    unplanned task. So the board learns WHO and WHAT immediately, and the plan is filled
    in with `update` once it is real.

    One per session. A founder who sends three messages about one task gets one card, not
    three, because the ledger is only worth reading while it does not drift.

    `opener` is the harness session id, which survives the move into a worktree that
    `session_id` does not. It used to be the BRANCH that decided whose card this was, and
    every session starts in the main checkout on the trunk: the second session's first
    message retitled the first session's card, and the first session's work left the board.
    """
    if not statement.strip():
        return None
    opener = opener or session_id
    # Held under any id this session has had. Claimed in the main checkout and spoken to
    # again from its own tree, it is one session on one card — and the founder's next line
    # filed a second card for work already on the board, the drift #131 describes.
    if held_by(ctx, session_id):
        return None
    said = statement.strip().splitlines()[0][:120]
    mine = opened_for(ctx, opener)
    if mine is not None:
        # FOLLOWS the founder while nobody has claimed it. Their first message is often a
        # remark rather than the work — «потом как все задачи на доске доделаю» cleared the
        # bar and sat on the board as a task, which is the drift the ledger exists not to
        # have. The statement itself already follows them; the card had no reason not to
        # (#170).
        #
        # Only while UNTOUCHED. Once a session has written anything on it — a plan, a note,
        # a title of its own — overwriting its title with whatever was said next clobbers
        # work with conversation: a card about a login-code budget alarm was renamed
        # «тебя можно закрывать?», with what it was about left only in its body (#256).
        if mine.title != said and _untouched(mine):
            amend(ctx, mine.id, title=said)
        return None
    return add(ctx, said, branch=ctx.branch, source=FROM_THE_FOUNDER, opened_by=opener)


def add(ctx: GitContext, title: str, body: str = "", branch: str = "",
        paths: list[str] | None = None, done_when: str = "", source: str = "",
        after: list[str] | None = None, together: list[str] | None = None,
        opened_by: str = "") -> Task:
    """Allocate an id and create the task under one lock.

    Scanning for the highest id and then writing the file is a read-modify-write, and
    eight sessions doing it at once is the operating mode this plugin is for. Unlocked,
    concurrent adds hand the same number to several tasks; the duplicates then merge
    cleanly, because one file per task is exactly what does not conflict — and after
    that `claim 0007` and `done 0007` silently act on whichever one `find` reaches
    first. The lock is held across both steps or it buys nothing.
    """
    return park(ctx, title, body=body, branch=branch, paths=paths or [], source=source,
                done_when=done_when, after=after, together=together, opened_by=opened_by)


def park(ctx: GitContext, title: str, body: str = "", branch: str = "",
         paths: list[str] | None = None, source: str = "", done_when: str = "",
         after: list[str] | None = None, together: list[str] | None = None,
         opened_by: str = "") -> Task:
    """Hand a task to a session that has not happened yet.

    The scene this exists for: a chat with more work in it than belongs in one chat, and
    the founder saying "leave that for another session". Before this the answer was a
    markdown file somebody invented on the spot — which is a second task system, in a
    repository that already has one, with nothing keeping the two honest.
    """
    with store.file_lock(store.tier_b(ctx, ALLOC_LOCK)):
        task_id = next_id(ctx)
        path = plan_dir(ctx, NEXT) / f"{task_id}-{slug(title)}.md"
        store.atomic_write(
            path,
            _render(task_id, title, NEXT, "", branch, body, paths, source,
                    done_when=done_when, after=after, together=together,
                    opened_by=opened_by),
            mode=0o644
        )
    return _load(path, NEXT)


def _labelled(heading: str, body: list[str]) -> list[str]:
    """One optional block of `show`, or nothing when it has nothing to say."""
    return [heading, *body, ""] if body else []


def _order_lines(task: Task) -> list[str]:
    out = []
    if task.after:
        out.append(f"  not until {', '.join(task.after)} has landed")
    if task.together:
        out.append(f"  ships in the same change as {', '.join(task.together)}")
    return out


def show(task: Task) -> str:
    """Everything the next session needs, in one read.

    Deliberately NOT on the board. The board is injected into every session and pays for
    itself every time; a full handoff is wanted by exactly one session, the one picking
    this up, and putting it in front of the other seven is how a context budget dies.
    """
    lines = [f"{task.id}  {task.title}", ""]
    lines += _labelled("FILES:", [f"  - {p}" for p in task.paths])
    lines += _labelled("ALSO WROTE (not among its files):", [f"  - {p}" for p in wrote_beyond(task)])
    lines += _labelled("DONE WHEN:", [f"  {task.done_when}"] if task.done_when else [])
    lines += _labelled("WAITING ON:", [f"  {task.blocker}"] if task.blocker else [])
    lines += _labelled("ORDER:", _order_lines(task))
    lines.append("HANDOFF:")
    lines += [f"  {line}" for line in (task.body or NO_DETAIL).splitlines()]
    if task.branch:
        lines += ["", f"parked from branch {task.branch}"]
    return "\n".join(lines)


def find(ctx: GitContext, task_id: str) -> Task | None:
    for task in load_all(ctx):
        if task.id == task_id.zfill(4) or task.id == task_id:
            return task
    return None


def copies(ctx: GitContext, task_id: str, states: tuple[str, ...] = STATES) -> list[Task]:
    """Every file in this clone that IS this task — one per worktree carrying a copy.

    `find` answers "which copy speaks for this task"; this answers "which files have to
    move when it changes state". They were the same question while a ledger had one copy,
    and they stopped being the same the moment reading unioned the siblings (#123): a
    transition moved the copy `find` returned and left the others exactly where they were,
    so `done` printed success while the board went on showing the task as waiting, and
    `list` read the stale copy back (#212).

    Undeduplicated on purpose. `load_all` keeps the most advanced copy per filename, which
    is the right answer for a reader and the wrong one for a writer — the copies it hides
    are precisely the ones left behind.

    Matched by id and not by filename, because the same task carries a different slug in a
    tree where its title was amended, and those copies are the ones that outlive the board.

    `states` widens it past the board, for the one transition that starts off it: `reopen`
    of a withdrawn card.
    """
    wanted = task_id.zfill(4)
    out: list[Task] = []
    for root in sibling_worktrees(ctx) or [ctx.worktree_root]:
        label = "" if hostos.resolve(root) == hostos.resolve(ctx.worktree_root) else root.name
        for name, path in _cards_under(root, states):
            task = _load(path, name) if path.name.split("-", 1)[0] in (wanted, task_id) else None
            if task:
                task.worktree = label
                out.append(task)
    # This tree first, so a caller that reports one file reports the one the reader can see.
    return sorted(out, key=lambda t: (1 if t.worktree else 0, t.worktree, t.path.name))


def reconcile_copies(ctx: GitContext) -> int:
    """Bring every copy of every task up to the state the board already shows it in.

    The repair for ledgers older transitions scattered: they moved the copy the command
    could see and no other, so the files disagreed while the board — which keeps the most
    advanced copy — read correctly, right up until the tree holding the advanced copy was
    removed and the task came back from the dead (#210, #212).

    Forward only: this can bring a stale copy up to a closure, never undo one. The one move
    back past a closure, `reopen`, moves every copy itself, so it leaves none behind here.
    """
    moved = 0
    for task in load_all(ctx):
        for copy in copies(ctx, task.id):
            if STATES.index(copy.state) >= STATES.index(task.state):
                continue
            if _move_if_there(copy, task.state, owner=copy.owner, branch=copy.branch) is not None:
                moved += 1
    return moved


def _move_every(ctx: GitContext, task_id: str, state: str, **kwargs) -> Task | None:
    """Carry one transition to every copy of the task, and answer with the nearest one.

    A closure that reaches one worktree is a closure that dies with `git worktree remove`
    — reported as tasks coming back as `next` after the tree that closed them was removed
    (#210). Moving every copy makes the transition a fact about the repository rather than
    about the directory the command happened to be run from.
    """
    landed: Task | None = None
    for copy in copies(ctx, task_id):
        moved = _move_if_there(copy, state, **kwargs)
        if moved is not None and (landed is None or (landed.worktree and not copy.worktree)):
            landed = moved
    return landed


def _git(args: list[str], cwd: Path) -> tuple[int, str]:
    """Run one git command in a tree, answering with its status and output.

    Separate from `gitctx._run` on purpose: that module promises never to shell out to
    anything that mutates the repository, and the calls below write the index. The
    promise is worth keeping where it is made, so the writing lives here.
    """
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            encoding="utf-8", errors="surrogateescape",
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return proc.returncode, proc.stdout.strip()


def follow_in_git(source: Path, target: Path) -> bool:
    """Take a TRACKED task file out of the index when it moves, rather than carry it along.

    A transition is a rename on disk, and a bare unstaged `D` with no counterpart is what it
    left in git while the founder's ignore rule hid the new copy — fifty of them, each one
    looking like lost work (#208). The answer to that was `add -f` of the new path, a staged
    rename, and it is what put the ledger BACK into git after decision 0018 took it out: a
    tree cut from a trunk that still tracked its cards staged `R next/0061 -> done/0061` on
    the first `done`, and the tree's next commit carried the card back in.

    So nothing is added any more. The path the card left is taken out of the index — the
    one staged deletion 0018 accepts, committed with whatever the tree commits next — and so
    is the path it arrived at, if some commit had put it there; the card stays on disk,
    where the exclude rule hides it. Only for a file git ALREADY tracks: a ledger the founder
    never committed is not touched, and nothing is granted a place in their history (0008).

    Never raises, and answers whether the index actually moved — a ledger transition that
    fails because git is busy is a task the founder cannot pause.
    """
    tree = target.parent
    if not _git(["ls-files", "--", str(source), str(target)], tree)[1]:
        return False
    return _untrack([source, target], tree)


def _untrack(paths: list[Path], tree: Path) -> bool:
    """Take these paths out of one tree's index, leaving the files where they are."""
    names = [str(path) for path in paths]
    return _git(["rm", "--cached", "--quiet", "--ignore-unmatch", "--", *names], tree)[0] == 0


def _tracked(path: Path, tree: Path | None = None) -> bool:
    """Is git holding this file in the index of the checkout it sits in?

    Asked in the file's OWN directory unless the caller names a tree, because a worktree
    has its own index and asking the wrong one about a file answers no for a file that is
    tracked.
    """
    code, out = _git(["ls-files", "--error-unmatch", "--", str(path)], tree or path.parent)
    return code == 0 and bool(out)


def follow_across_trees(source: Path) -> bool:
    """Take a tracked ledger file out of the index of the tree it LEFT, when it changes checkout.

    The deletion belongs to the tree the file left — the one the carry runs in — and is
    staged there rather than left as the bare `D` fifty stranded files taught this
    repository to read as lost work (#208). The tree it arrived in, the main checkout, is
    another tree, and its index is not this one's to write: the sessions that start there
    take the ledger out of it themselves (`migrate.keep_the_ledger_out`), and a deletion
    staged from here was one more line in a commit nobody standing there made (#254).

    Same rule as `follow_in_git`: only for a file git ALREADY tracks. Where the founder
    does not commit the ledger, no index is touched and nothing is granted (0008).
    """
    if not _tracked(source):
        return False
    return _untrack([source], source.parent)


def stranded_deletions(root: Path, base: Path) -> list[Path]:
    """Ledger files git still has in its index and cannot find on disk.

    The trace a pre-1.61.1 transition left behind: the file was unlinked and rewritten one
    directory across, git was never told, and where an ignore rule hides the new copy the
    only visible half is the deletion. Absolute paths, so a caller standing anywhere can
    act on them.
    """
    code, out = _git(["ls-files", "--deleted", "--", str(base)], root)
    if code != 0 or not out:
        return []
    return [root / line for line in out.splitlines() if line.strip()]


def _move(task: Task, state: str, owner: str = "", branch: str = "",
          blocker: str | None = None, paused_by: str = "",
          reopened_over: list[str] | None = None) -> Task:
    """A state transition is a rename in the working tree, and never an addition in git.

    Where git still tracks the card, `follow_in_git` takes it out of the index rather than
    staging the rename, because the ledger is out of git (decision 0018) — the index of the
    tree the command runs in, never a sibling's (#254). The move itself is
    plain filesystem work, so that a repository where git is unavailable or the file
    untracked still transitions.

    The rename happens where the FILE is, not where the caller is. Now that the ledger
    reads across siblings, `plan_dir(ctx, ...)` would have written the moved copy into
    this worktree while leaving the original in place — two files, one id, both claiming
    to be the truth, and the sibling still showing it unclaimed.
    """
    target_dir = task.path.parent.parent / state
    store.ensure_dir(target_dir)
    target = target_dir / task.path.name

    text = task.path.read_text(encoding="utf-8", errors="replace")
    meta, body = _frontmatter(text)
    owner, blocker, reopened_over = _bound_to_state(meta, state, owner, blocker, reopened_over)
    updated = _render(
        task.id,
        meta.get("title", task.title),
        state,
        owner,
        branch or meta.get("branch", ""),
        body,
        # Carried, not dropped. A transition that forgets the files and the finish
        # condition hands the next session the thin task the ledger exists to prevent.
        [p.strip() for p in meta.get("paths", "").split(",") if p.strip()],
        meta.get("source", ""),
        meta.get("done_when", ""),
        blocker,
        meta.get("created_at", ""),
        _ids(meta.get("after", "")),
        _ids(meta.get("with", "")),
        opened_by=meta.get(OPENED_BY, ""),
        # Written by a pause and by nothing else: any other move takes the card out of
        # `paused`, and with it the claim that some session's turn ended by setting it down.
        paused_by=paused_by,
        reopened_over=reopened_over,
        also_wrote=_listed(meta.get(ALSO_WROTE, "")),
    )
    store.atomic_write(target, updated, mode=0o644)
    if target != task.path:
        task.path.unlink(missing_ok=True)
        # This tree's index only: staged in a sibling's, the move rode its next commit into
        # a pull request about something else (#254). There it moves on disk alone.
        if not task.worktree:
            follow_in_git(task.path, target)
    moved = _load(target, state)
    if moved:
        moved.worktree = task.worktree
    return moved


def _bound_to_state(meta: dict[str, str], state: str, owner: str, blocker: str | None,
                    reopened_over: list[str] | None) -> tuple[str, str, list[str]]:
    """The owner, blocker and reopen mark a card carries into `state`, where the move names none.

    Each lives only in the states it says something about. The owner survives a CLOSURE, and
    only a closure: `done` used to clear it, so a card carried no trace of who finished it, and
    the gates ask exactly that — a session that claimed a card, did the work and closed it was
    told "nothing on the board says this session is working", with `claim` answering "task is
    already done" (#220). `pause` and `next` still release it: they hand the work back.

    The blocker is what a PAUSED card waits on. Carried by every move, a pause's blocker rode
    `claim` into `doing` and on into `done`, and `show` printed WAITING ON over work in flight
    and work finished (#307). The reopen mark lasts until the card is closed again, when it no
    longer says what the reopen was over.
    """
    owner = owner or (meta.get("owner", "") if state in (DOING, DONE) else "")
    if blocker is None:
        blocker = meta.get("blocker", "") if state == PAUSED else ""
    if reopened_over is None:
        reopened_over = [] if state == DONE else _listed(meta.get(REOPENED_OVER, ""))
    return owner, blocker, reopened_over


def _move_if_there(task: Task, state: str, **kwargs) -> Task | None:
    """`_move`, or None when a sibling moved or removed the card since it was read.

    The sweeps a session start runs read every card first and move some of them after, with
    no lock: a sibling moving one in between ended the hook with `FileNotFoundError`, on the
    founder's machine on 2.3.0 and again on 2.6.0, and that session's board never built. The
    card is the sibling's to have moved; `claim` reads it again instead, under its lock.
    """
    try:
        return _move(task, state, **kwargs)
    except FileNotFoundError:
        return None


IDLE_HOURS = 24.0


def _stale_for(task: Task, now: float, hours: float) -> float:
    """Hours since this task last moved, or 0 when that cannot be read."""
    stamp = task.updated_at or task.created_at
    try:
        moved = time.mktime(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ"))
    except (ValueError, TypeError):
        return 0.0
    idle = (now - (moved - time.timezone)) / 3600.0
    return idle if idle > hours else 0.0


def _still_on_it(ctx: GitContext, task: Task) -> bool:
    """Is the owner touching this task's own files right now?

    The reason this is not just a clock. A session can hold one task for two days and be
    working on it the whole time; reclaiming that would take work off somebody mid-change,
    which is worse than the stale row it was meant to fix. So the clock only decides for a
    task whose OWNER has moved on to other files.
    """
    from . import sessions

    holder = sessions.get(ctx, task.owner) if task.owner else None
    if holder is None or not sessions.is_live(ctx, holder):
        return False
    # The owner under every id it has had. It claims in the main checkout and works in its
    # own tree, where every touch lands on the tree's id — read from the id the card names,
    # a session that never stopped looked idle from the moment it moved.
    records = [sessions.get(ctx, one) for one in sessions.identities(ctx, task.owner)]
    working = [record for record in records if record is not None]
    if not task.paths:
        return not all(sessions.is_idle(record) for record in working)
    return bool(carried_by(task, [rel for record in working for rel in record.last_touched]))


def sweep_idle(ctx: GitContext, hours: float = IDLE_HOURS) -> list[Task]:
    """Return work that stopped moving to the queue, and say so in the task itself.

    `reap` already releases the tasks of a session that DIED. Nothing covered the commoner
    case: a live chat that claimed 0007, moved on to something else, and left it reading
    `doing` on every board for the rest of the week. The board's whole claim is that it
    says what is in flight, and a row nobody is working on is the claim being false.

    Back to `next`, not to `paused`: paused means waiting on something nameable, and this
    is waiting on nobody. It goes back where anyone can pick it up, carrying a line saying
    what happened so the next session does not rediscover it.
    """
    from . import sessions

    now = time.time()
    moved: list[Task] = []
    for task in load_all(ctx, DOING):
        idle = _stale_for(task, now, hours)
        if not idle or _still_on_it(ctx, task):
            continue
        # By the name the chat answers to as well, so whoever reads this can ask it (#253).
        note = (f"[{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now))}] returned to the "
                f"queue: claimed by {sessions.called(ctx, task.owner) if task.owner else 'nobody'}"
                f" and untouched for {int(idle)}h.")
        task.body = f"{task.body}\n\n{note}".strip() if task.body else note
        released = _released(task)
        if released:
            moved.append(released)
    return moved


# A queue is only an answer to "what can I start" while somebody would actually start it.
# `sweep_idle` moves `doing` back to `next` and nothing has ever moved anything OUT, so
# `next` is a one-way sink: every card ever filed and not done is still standing in it.
# Empty in this repository and 60+ deep in the one the founder actually builds in.
QUEUE_STALE_DAYS = 21.0


def sweep_queue(ctx: GitContext, days: float = QUEUE_STALE_DAYS) -> list[Task]:
    """Set aside queued work nobody has picked up, with the reason written on it.

    To `paused`, which is the state for waiting on something nameable — and this is
    waiting on the one thing that is always nameable: somebody deciding it still matters.
    `sweep_idle` refuses `paused` for the opposite case and is right to; work that was in
    flight is waiting on nobody and belongs where anyone can take it.

    Deleting is not on the table. `claude-bp-plan resume` brings it straight back, and the
    file was never removed — so the cost of being wrong here is one command.
    """
    if days <= 0:
        return []
    now = time.time()
    moved: list[Task] = []
    for task in load_all(ctx, NEXT):
        idle = _stale_for(task, now, days * 24.0)
        if not idle or task.owner:
            continue
        blocker = f"nobody picked this up in {int(idle // 24)}d — resume it if it still matters"
        parked = _move_if_there(task, PAUSED, blocker=blocker)
        if parked:
            moved.append(parked)
    return moved


def _released(task: Task) -> Task | None:
    """`task`, with its amended body, back in `next`; None when a sibling moved it first."""
    return _move_if_there(task, NEXT) if _rewritten_if_there(task) else None


def _rewrite_body(task: Task) -> None:
    """Persist an amended body in place, leaving the frontmatter as it stands."""
    meta, _ = _frontmatter(task.path.read_text(encoding="utf-8", errors="replace"))
    _write_as_it_stands(task.path, meta, task.body)


def _rewritten_if_there(task: Task) -> bool:
    """`_rewrite_body`, or False when a sibling moved or removed the card since it was read, for
    the reason `_move_if_there` gives."""
    try:
        _rewrite_body(task)
    except FileNotFoundError:
        return False
    return True


def _write_as_it_stands(path: Path, meta: dict[str, str], body: str) -> None:
    """A card written back with exactly this front matter: no field re-rendered, no time
    moved."""
    head = "\n".join(f"{k}: {v}" for k, v in meta.items())
    store.atomic_write(path, f"---\n{head}\n---\n\n{body}\n", mode=0o644)


def name_the_pauser(ctx: GitContext, task_id: str, session_id: str) -> int:
    """Write who paused a card onto every copy of it that names nobody, and nothing else: its
    time is the moment of the pause, which the Stop gate measures writes against. How many
    copies it wrote."""
    written = 0
    for copy in copies(ctx, task_id):
        if copy.paused_by:
            continue
        meta, body = _frontmatter(copy.path.read_text(encoding="utf-8", errors="replace"))
        _write_as_it_stands(copy.path, {**meta, PAUSED_BY: _one_line(session_id)}, body)
        written += 1
    return written


def blockers(ctx: GitContext, task: Task) -> list[str]:
    """The ids this task named with `--after` that have not landed yet.

    Not done is blocking, including an id that names nothing: a task waiting on `0035`
    when no `0035` exists is waiting forever, and reading that as clear would be the
    silent failure rather than the visible one.
    """
    if not task.after:
        return []
    landed = {t.id for t in load_all(ctx) if t.state == DONE}
    return [wanted for wanted in task.after if wanted not in landed]


def relations(ctx: GitContext, task: Task) -> str:
    """What `list` shows beside a task so "can I start this" needs no design document."""
    notes = []
    waiting = blockers(ctx, task)
    if waiting:
        notes.append(f"after {', '.join(waiting)}")
    if task.together:
        notes.append(f"with {', '.join(task.together)}")
    return "; ".join(notes)


def startable(ctx: GitContext) -> list[Task]:
    """Queued work with nothing in front of it — the answer to "what can I start now"."""
    return [t for t in load_all(ctx, NEXT) if not blockers(ctx, t)]


def activity(ctx: GitContext, task: Task) -> str:
    """Whether a chat is working on this RIGHT NOW, derived rather than stored.

    Stored activity is the crutch: a flag saying "in progress" is written by a session that
    then crashes, and it stays true forever — which is precisely the case the reader needs
    it for. The session registry already knows who is alive and when they were last seen,
    so the ledger asks it instead of keeping a second copy that can disagree.

    Three answers, and the third is the one that was missing entirely. The board printed
    the owner's id and nothing about it, so a task a live chat is editing this minute and
    one abandoned by a crashed session three days ago looked identical.
    """
    if task.state != DOING or not task.owner:
        return ""
    from . import sessions

    holder = sessions.get(ctx, task.owner)
    if holder is None:
        return f"claimed by {task.owner[:8]}, which has no record — reclaimable"
    if not sessions.is_live(ctx, holder):
        return f"held by {sessions.label(holder)}, which is gone — reclaimable"
    idle = max(time.time() - float(holder.heartbeat_at or 0), 0)
    return f"active in {sessions.label(holder)}, seen {_ago(idle)} ago"


def _ago(seconds: float) -> str:
    if seconds < 90:
        return f"{int(seconds)}s"
    if seconds < 5400:
        return f"{int(seconds // 60)}m"
    return f"{int(seconds // 3600)}h"


def pause(ctx: GitContext, task_id: str, blocker: str,
          session_id: str = "") -> tuple[Task | None, str]:
    """Stop work and say what would restart it. `session_id` is who asks (see `_not_theirs`).

    The blocker is required. "Paused" without one is indistinguishable from abandoned, and
    the next session has no way to tell whether it is waiting on a decision, a credential,
    somebody else's merge, or nothing at all.

    The session asking is written on the card as the one that paused it (`paused_by`), and
    stays there while the card is paused: the Stop gate reads it to tell a turn that ended
    on a pause from one that walked away from its card (#264).
    """
    if len(blocker.strip()) < MIN_BLOCKER_CHARS:
        return None, (
            "a pause needs to say what would lift it — name the decision, the credential, "
            "the merge or the answer this is waiting on"
        )
    with store.file_lock(store.tier_b(ctx, CLAIM_LOCK)):
        task = find(ctx, task_id)
        if task is None:
            return None, no_task(ctx, task_id)
        if task.state == DONE:
            return None, where_it_stands(task)
        refused = _not_theirs(ctx, task, session_id)
        if refused:
            return None, refused
        moved = _move_every(ctx, task_id, PAUSED, blocker=blocker.strip(), paused_by=session_id)
        return moved or task, ""


# What each state a card can stand in is, and the command that moves it on from there. Every
# refusal about a card's state is read off this, so it names a command that runs as printed
# (decision 0020). A state no command leaves is a card the ledger can no longer move: `done` was
# one — `resume` said "not paused", `claim` "already done" — and a card closed by mistake was
# filed again, its history split across two numbers (#307). `tests/test_a_closed_card_reopens.py`
# runs each command a refusal here names, from every state.
_ONWARD = {
    NEXT: ("is in the queue", "`claim` takes it", "claude-bp-plan claim {id}"),
    DOING: ("is in flight", "`claim` takes it over where its holder is gone",
            "claude-bp-plan claim {id}"),
    PAUSED: ("is paused", "`resume` returns it to the queue", "claude-bp-plan resume {id}"),
    DONE: ("is already done", "`reopen` returns it to the queue with its history and files",
           "claude-bp-plan reopen {id}"),
    WITHDRAWN: ("was withdrawn: no work followed the message that opened it",
                "`reopen` returns it to the queue", "claude-bp-plan reopen {id}"),
}


def where_it_stands(task: Task) -> str:
    """Why a command that cannot act on `task` in its state refused, and the one that can."""
    stands, does, command = _ONWARD[task.state]
    return f"task {task.id} {stands} — {does}:\n  {command.format(id=task.id)}"


def withdrawn(ctx: GitContext, task_id: str) -> Task | None:
    """The card by this number `withdraw_unplanned` took off the board, if it is off it."""
    found = copies(ctx, task_id, (WITHDRAWN,))
    return found[0] if found else None


def no_task(ctx: GitContext, task_id: str) -> str:
    """Why no card on the board answers to this number: none was filed, or it was withdrawn.

    "no task 0123" was all a session told to claim 0123 heard about a card a Stop had withdrawn
    (decision 0027), which keeps it on disk precisely because somebody may have its number.
    """
    gone = withdrawn(ctx, task_id)
    return where_it_stands(gone) if gone is not None else f"no task {task_id}"


def _not_theirs(ctx: GitContext, task: Task, session_id: str) -> str:
    """Why the session asking may not pause or close `task`, or "" when it may.

    A live sibling's card is its own to hand back or to finish. `claude-bp-plan claim` refused
    one while `pause` and `done` took it, and the sibling's next write was then refused for
    having nothing on the board. Only a session this clone has registered is asked: the
    founder at a terminal, this plugin closing the cards a delivery carried, and a process
    that merely inherited somebody's session id are nobody's sibling here.
    """
    from . import sessions

    if not session_id or sessions.get(ctx, session_id) is None:
        return ""
    return _held_elsewhere(ctx, task, sessions.identities(ctx, session_id))


def resume(ctx: GitContext, task_id: str) -> tuple[Task | None, str]:
    """Return a paused task to the queue, clearing the blocker that held it.

    Judged and moved under the lock a claim takes, as `pause` is: a card somebody claimed
    since it was read here would go back to the queue from under them.
    """
    with store.file_lock(store.tier_b(ctx, CLAIM_LOCK)):
        task = find(ctx, task_id)
        if task is None:
            return None, no_task(ctx, task_id)
        if task.state != PAUSED:
            return None, where_it_stands(task)
        return _move_every(ctx, task_id, NEXT, blocker="") or task, ""


def reopen(ctx: GitContext, task_id: str, session_id: str = "") -> tuple[Task | None, str]:
    """Put a closed card, or a withdrawn one, back in the queue as the same card.

    `done` had no way back: `resume` answered "not paused", `claim` "already done", and a card
    closed by mistake was filed again, with its history and whatever named its number — notes,
    a scheduled reminder — left on the first (#307). The same card returns, its files, its
    condition, its order and its history kept, and a line on it saying it was reopened. Every
    copy in every tree moves, under the lock a claim takes: a `done` copy left anywhere would
    outrank it (`_ADVANCEMENT`). To `next` and unclaimed, which is what the queue means.

    What its files hold is written on it (`_fingerprints`), because the delivery that carried
    them before is the work it was reopened over: settled by the Stop gate as delivered, it
    closed the card again at the end of the turn that reopened it (`untouched_since_reopened`).

    A live sibling's card is its own to reopen (`_not_theirs`). Whoever holds a card that comes
    `--after` this one is told it has not landed after all, as `complete` told them it had.
    """
    from . import sessions

    with store.file_lock(store.tier_b(ctx, CLAIM_LOCK)):
        task, refused = _reopenable(ctx, task_id, session_id)
        if task is None:
            return None, refused
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        by = f" by {sessions.called(ctx, session_id)}" if session_id else ""
        landed = _reopen_every_copy(ctx, task_id, f"[{stamp}] reopened from {task.state}{by}.",
                                    _fingerprints(ctx, task))
    _tell_who_comes_after(ctx, task.id)
    return landed or task, ""


def _reopenable(ctx: GitContext, task_id: str, session_id: str) -> tuple[Task | None, str]:
    """The card as it stands now, when this session may reopen it. (None, why not) otherwise."""
    task = find(ctx, task_id) or withdrawn(ctx, task_id)
    if task is None:
        return None, f"no task {task_id}"
    if task.state not in (DONE, WITHDRAWN):
        return None, where_it_stands(task)
    refused = _not_theirs(ctx, task, session_id)
    return (None, refused) if refused else (task, "")


def _reopen_every_copy(ctx: GitContext, task_id: str, note: str, over: list[str]) -> Task | None:
    """Every copy of the card, wherever it stands, into `next` with `note` added to its history
    and `over` as its reopen mark; the copy nearest this tree, or None if none was left to move."""
    landed: Task | None = None
    for copy in copies(ctx, task_id, (*STATES, WITHDRAWN)):
        try:
            copy.body = _with(copy, note).strip()
            _rewrite_body(copy)
        except FileNotFoundError:
            continue
        moved = _move_if_there(copy, NEXT, blocker="", reopened_over=over)
        if moved is not None and (landed is None or (landed.worktree and not copy.worktree)):
            landed = moved
    return landed


def _tell_who_comes_after(ctx: GitContext, task_id: str) -> None:
    """Tell each live session holding a card `--after` this one that it has not landed now."""
    from . import inbox, sessions

    live = {s.session_id for s in sessions.live_sessions(ctx)}
    for waiting in load_all(ctx, DOING):
        if task_id in waiting.after and waiting.owner in live:
            inbox.post(ctx, waiting.owner,
                       f"{task_id} was reopened — {waiting.id} comes after it, and it has not "
                       "landed after all.", sender=task_id)


def _fingerprint(ctx: GitContext, paths: list[str], ref: str) -> str:
    """One hash over what `ref` holds at each of `paths`, or "" where git cannot say.

    Each path as git stores it: a file's blob, a directory's tree, a dash where nothing is.
    Content and not commits, so a squash merge or a rebase of the same work reads as the same
    work; and one hash per card, because whether its work moved is all a delivery asks of it.
    """
    names = sorted({path.strip().rstrip("/") for path in paths if path.strip().rstrip("/")})
    if not names or not ref:
        return ""
    code, out = _git(["--literal-pathspecs", "ls-tree", "-z", "--full-tree", ref, "--", *names],
                     ctx.worktree_root)
    if code != 0:
        return ""
    held: dict[str, str] = {}
    for entry in out.split("\0"):
        described, _, path = entry.partition("\t")
        if path and described.split():
            held[path] = described.split()[-1]
    said = "\n".join(f"{name} {held.get(name, '-')}" for name in names)
    return hashlib.sha256(said.encode("utf-8", "surrogateescape")).hexdigest()[:16]


def _fingerprints(ctx: GitContext, task: Task) -> list[str]:
    """What `task`'s files hold wherever its work could be read back from at a reopen: this
    tree, the trunk as this clone last fetched it and as it holds it, and the card's branch."""
    from .gitctx import trunk

    found = trunk(ctx)
    refs = ("HEAD", found.remote, found.name, task.branch)
    prints = (_fingerprint(ctx, task.paths, ref) for ref in dict.fromkeys(r for r in refs if r))
    return list(dict.fromkeys(found for found in prints if found))


def untouched_since_reopened(ctx: GitContext, task: Task) -> bool:
    """Was `task` reopened, with its files at this tree's HEAD what they were then?

    A delivery of them then carries the work the card was reopened over, so it neither closes
    the card nor is owed its close. False for a card no reopen marked, and where git cannot
    say: those are judged as they always were.
    """
    if not task.reopened_over:
        return False
    now = _fingerprint(ctx, task.paths, "HEAD")
    return bool(now) and now in task.reopened_over


def clear_blockers_off_pause(ctx: GitContext) -> int:
    """Take the blocker off each copy of a card that is not paused, its time kept. How many.

    The state `_move` used to leave: a pause's blocker carried by `claim` into `doing` and by
    `done` past it, so `show` said WAITING ON over work in flight and over work finished.
    """
    cleared = 0
    off_pause = tuple(state for state in STATES if state != PAUSED)
    with store.file_lock(store.tier_b(ctx, CLAIM_LOCK)):
        for root in sibling_worktrees(ctx) or [ctx.worktree_root]:
            for _, path in _cards_under(root, off_pause):
                try:
                    meta, body = _frontmatter(path.read_text(encoding="utf-8", errors="replace"))
                    if meta.get("blocker", "").strip():
                        _write_as_it_stands(path, {**meta, "blocker": ""}, body)
                        cleared += 1
                except OSError:
                    continue
    return cleared


def amend(ctx: GitContext, task_id: str, note: str = "", paths: list[str] | None = None,
          done_when: str = "", title: str = "") -> tuple[Task | None, str]:
    """Update what a task knows without changing which task it is.

    A task learns things while it waits — a file turns out to be the wrong one, a
    condition gets sharper. Without this the only ways to record that were to park a
    second task, which splits the identity, or to rewrite the file by hand, which the
    worktree gate refuses from the main checkout.
    """
    # Under the lock every transition takes. Each copy is written back where it was read,
    # so a card moved in between came back in the state it had left: a second copy of it,
    # which the board then ranks against the one that moved.
    with store.file_lock(store.tier_b(ctx, CLAIM_LOCK)):
        task = find(ctx, task_id)
        if task is None:
            return None, no_task(ctx, task_id)
        # Written into every copy for the same reason a transition moves every copy: a note
        # that reaches one worktree is a note the next reader does not get, and the copy it
        # did not reach is the one that survives `git worktree remove` (#210).
        amended: Task | None = None
        for copy in copies(ctx, task_id) or [task]:
            store.atomic_write(copy.path, _amended(copy, note, paths, done_when, title),
                               mode=0o644)
            reloaded = _load(copy.path, copy.state)
            if reloaded is None:
                continue
            reloaded.worktree = copy.worktree
            if amended is None or (amended.worktree and not copy.worktree):
                amended = reloaded
        return amended, ""


def _amended(task: Task, note: str, paths: list[str] | None, done_when: str, title: str,
             stamped: str = "") -> str:
    """One task file rewritten with what it has just learned, and nothing else changed.

    Everything absent from the amendment is carried, `after` and `with` included — they
    were dropped by omission here, so a note on an ordered task silently cut it loose from
    the order it was written to respect.
    """
    meta, body = _frontmatter(task.path.read_text(encoding="utf-8", errors="replace"))
    return _render(
        task.id, title.strip() or meta.get("title", task.title), task.state, task.owner,
        task.branch,
        note.strip() or body,
        paths if paths is not None else task.paths,
        meta.get("source", ""),
        done_when.strip() or task.done_when,
        task.blocker,
        meta.get("created_at", ""),
        task.after,
        task.together,
        opened_by=meta.get(OPENED_BY, ""),
        paused_by=task.paused_by,
        stamped=stamped,
        reopened_over=task.reopened_over,
        also_wrote=task.also_wrote,
    )


# The block the Stop gate writes on a card a session paused, a line per agent the session stopped
# (decision 0082); `claude-bp-plan claim` says it again when the card is taken up.
STOPPED_AGENTS = ("Agents this session stopped at the pause; a SendMessage to the id resumes "
                  "each with its own context:")


def note_stopped_agents(ctx: GitContext, task_id: str, agents: list[tuple[str, str]]) -> list[str]:
    """Write on a paused card the agents its session stopped: (id, what it was sent to do).

    Added to the handoff of every copy, for the agents the card does not name yet, and only while
    the card is paused. Its stamp is kept: the Stop gate reads `updated_at` as when the card was
    set down, and a note this plugin writes is no move of the session's. The ids written.
    """
    with store.file_lock(store.tier_b(ctx, CLAIM_LOCK)):
        task = find(ctx, task_id)
        if task is None or task.state != PAUSED:
            return []
        block, fresh = _agents_block(task, agents)
        if not fresh:
            return []
        for copy in copies(ctx, task_id) or [task]:
            store.atomic_write(copy.path, _amended(copy, _with(copy, block), None, "", "",
                                                   stamped=copy.updated_at), mode=0o644)
        return fresh


def _agents_block(task: Task, agents: list[tuple[str, str]]) -> tuple[str, list[str]]:
    """The block naming each of `agents` the card does not name yet, and their ids."""
    fresh = [(ident, said) for ident, said in agents if ident and f"`{ident}`" not in task.body]
    lines = [f"- `{ident}`: {said or 'what it was sent to do went unrecorded'}" for ident, said in fresh]
    return ("\n".join([STOPPED_AGENTS, *lines]) if lines else ""), [ident for ident, _ in fresh]


def _with(copy: Task, block: str) -> str:
    """The handoff of this copy of a card with `block` after it."""
    _, body = _frontmatter(copy.path.read_text(encoding="utf-8", errors="replace"))
    kept = "" if body.strip() == NO_DETAIL else body.strip()
    return f"{kept}\n\n{block}"


def stopped_agents(task: Task) -> list[str]:
    """The lines of the agents a pause stopped, as the card names them; none where it names none."""
    out: list[str] = []
    inside = False
    for line in task.body.splitlines():
        if line.strip() == STOPPED_AGENTS:
            inside = True
        elif inside and line.startswith("- `"):
            out.append(line)
        else:
            inside = False
    return out


def _unplanned(task: Task) -> str:
    """Why this card cannot be started yet, or "" when it carries a plan.

    Separate from `claim` so the rule reads as one thing rather than as four branches
    inside a function that is also about ownership and liveness.
    """
    fixes = {
        "--done-when": '--done-when "<what has to become true>"',
        "--paths": "--paths <files you expect to touch>",
    }
    missing = [
        need for need, got in (("--done-when", task.done_when.strip()), ("--paths", task.paths))
        if not got
    ]
    if not missing:
        return ""
    how = " ".join(fixes[need] for need in missing)
    return (
        f"task {task.id} cannot be started without a plan: {' and '.join(missing)}.\n"
        f"  claude-bp-plan update {task.id} {how}\n"
        "One line each is enough. The paths are what the drift gate measures against."
    )


# Held from the read to the rename by every transition that decides WHO holds a card —
# `claim`, `pause`, `done`. Unlocked, two sessions claiming one card both read it free, both
# printed "claimed", and the file named whichever wrote last; or one of them died on a file
# the other had already moved.
CLAIM_LOCK = "plan-claim.lock"

# How many times a claim reads a card that keeps moving under it. `resume`, the sweeps and
# the reaper move files without the lock, and a card that moved once has been re-read.
CLAIM_READS = 2


def _held_elsewhere(ctx: GitContext, task: Task, mine: set[str]) -> str:
    """Why a LIVE session other than this one holds `task`, or "" when none does.

    Liveness is checked rather than assumed: a claim held by a crashed session is taken
    over, which is the difference between a work ledger and a graveyard.
    """
    from . import sessions

    if not task.owner or task.owner in mine:
        return ""
    holder = sessions.get(ctx, task.owner)
    if holder is None or not sessions.is_live(ctx, holder):
        return ""
    return f"task {task.id} is held by live session {sessions.label(holder)}"


def _claimable(ctx: GitContext, task_id: str, session_id: str) -> tuple[Task | None, str]:
    """The card as it stands now, when this session may take it. (None, why not) otherwise."""
    from . import sessions

    task = find(ctx, task_id)
    if task is None:
        return None, no_task(ctx, task_id)
    if task.state == DONE:
        return None, where_it_stands(task)
    mine = sessions.identities(ctx, session_id)
    # This session's already, under the id it had where it claimed it: in the main
    # checkout, before it entered its own tree. Handed to the id it has now, never refused
    # as a live sibling's — that sibling is itself, and the only other way out was filing
    # the same work twice (#131). Its plan was demanded when it was first claimed.
    if task.owner in mine:
        return task, ""
    # The plan, demanded where the plan has to exist. `pre-tool` already refuses a write
    # that no claimed card covers, so requiring it HERE is what makes "no code without a
    # plan" binding — and it costs the founder nothing, where the harness's own plan mode
    # ends in an approval dialog they spent several releases removing.
    #
    # At `claim` and not at `add`: filing a rough card has to stay a single line, or the
    # board stops being written to. Starting one is the moment the plan is owed.
    refused = _held_elsewhere(ctx, task, mine) or _unplanned(task)
    return (None, refused) if refused else (task, "")


def claim(ctx: GitContext, task_id: str, session_id: str, branch: str) -> tuple[Task | None, str]:
    """Take ownership. Returns (task, error). A task owned by a LIVE session is refused.

    Read, judged and moved under one lock (`CLAIM_LOCK`), and read again if the card moved
    anyway — a transition that takes no lock can still move the file between the read and
    the rename, and a claim that dies on a traceback has told nobody anything.
    """
    with store.file_lock(store.tier_b(ctx, CLAIM_LOCK)):
        for _ in range(CLAIM_READS):
            task, error = _claimable(ctx, task_id, session_id)
            if task is None:
                return None, error
            try:
                taken = _move(task, DOING, owner=session_id, branch=branch)
            except FileNotFoundError:
                continue
            return taken, ""
    return None, f"task {task_id} kept moving while it was being claimed — claim it again"


def hold(ctx: GitContext, task_id: str, session_id: str, branch: str) -> Task | None:
    """Put a card in `doing`, held by this session, for work it has already done; None where the
    card is gone, done, or a live sibling's. `claim` asks a plan first, which is owed before work
    begins: the Stop gate holds a card for files the session wrote that no card of its own named,
    and the paths are the plan it can be sure of (decision 0144)."""
    from . import sessions

    with store.file_lock(store.tier_b(ctx, CLAIM_LOCK)):
        task = find(ctx, task_id)
        if task is None or task.state == DONE or \
                _held_elsewhere(ctx, task, sessions.identities(ctx, session_id)):
            return None
        try:
            taken = _move(task, DOING, owner=session_id, branch=branch)
        except FileNotFoundError:
            return None
    return taken


def complete(ctx: GitContext, task_id: str, session_id: str = "") -> tuple[Task | None, str]:
    """Close a card. The finish condition is demanded at `claim`, not here.

    v1.26.0 demanded it at this end, which was the right rule at the wrong moment: a card
    that reaches `doing` has been through `claim`, so by the time anything is closed the
    condition already exists, and the check here could only ever fire for a file edited by
    hand. Asked where the plan is owed instead — before the work, not after it.

    `session_id` is who asks, and a live sibling's card is not theirs to close
    (`_not_theirs`).
    """
    with store.file_lock(store.tier_b(ctx, CLAIM_LOCK)):
        landed, refused = _close_every_copy(ctx, task_id, session_id)
    if landed is None:
        return None, refused
    _unfreeze(ctx, landed.id)

    # Whoever was waiting on this is waiting right now, in a session that will not be
    # restarted for hours. `startable` already answers "what can begin"; nobody reads it
    # again once they have decided they are blocked, so the answer has to travel to them.
    from . import inbox, sessions

    live = {s.session_id for s in sessions.live_sessions(ctx)}
    for waiting in load_all(ctx):
        if landed.id in waiting.after and waiting.owner in live and not blockers(ctx, waiting):
            inbox.post(
                ctx, waiting.owner,
                f"{task_id} is done — {waiting.id} is no longer blocked.",
                sender=task_id,
            )
    return landed, ""


def _unfreeze(ctx: GitContext, task_id: str) -> None:
    """A card done or withdrawn ends the freeze of its tests in every tree: the work it guarded
    is finished, and no word of the founder's is owed for that (decision 0121). A pause keeps it."""
    from . import freeze

    with contextlib.suppress(OSError):
        freeze.ended(ctx, task_id)


def _close_every_copy(ctx: GitContext, task_id: str, session_id: str) -> tuple[Task | None, str]:
    """Every copy of the card into `done`, under the claim lock: (the copy nearest this tree, "")
    or (None, why not).

    Every copy, not the one this directory happens to hold: see `_move_every`. And read again,
    as `claim` reads, when a sibling moved the card first: a move that takes no lock had ended
    a merge's hook with `FileNotFoundError` on the copy it was falling back to (#343).
    """
    for _ in range(CLAIM_READS):
        task = find(ctx, task_id)
        if task is None:
            return None, no_task(ctx, task_id)
        refused = _not_theirs(ctx, task, session_id)
        if refused:
            return None, refused
        landed = _move_every(ctx, task_id, DONE) or _move_if_there(task, DONE)
        if landed is not None:
            return landed, ""
    return None, (f"task {task_id} kept moving while it was being closed — close it again:\n"
                  f"  claude-bp-plan done {task_id}")


# The ledger had no closing half. `complete` had exactly one caller — the CLI — so a card
# reached `doing` because a gate demanded it and left `doing` only if somebody remembered
# to type the command. Nothing in eight releases ever did. Measured in this repository:
# card 0050 sat in `doing` for four days, across every session, over work that had been
# merged and tagged on the first of them.
#
# That is not untidiness. `doing` is the row every sibling reads to decide what is safe to
# touch, and a card whose work shipped is the board asserting a collision that cannot
# happen — the same lie the reaper and `sweep_idle` exist to stop telling from the other
# end. And the founder's own account of it is the sharper one: they had given the word to
# merge, and were then asked a second question about closing the cards, or waited for a
# command, or got nothing at all.
#
# So the delivery closes them, and the plugin does it rather than asking. Decision 0010
# already settles the authority: `+merge` is the founder's word on the work and the
# session does the rest without asking again. The card that claimed that work is the rest.


def carried_by(task: Task, delivered: list[str]) -> list[str]:
    """The files this card named that the delivery actually carried.

    A card cannot reach `doing` without naming its files — `claim` refuses one that does
    not — so every in-flight card has something to compare a delivery against. That makes
    "did this finish that card" a question with a mechanical answer instead of a judgement
    the model would have to be trusted for, which is decision 0002 applied to the closing
    end of the ledger rather than the opening one.

    ANY of the files rather than all of them. A card names the code it changes and the test
    that proves it, and half a dozen more when the work is a subsystem; a delivery that
    carried the change and not the fixture is still the delivery of that work. Demanding
    the whole list closes almost nothing, which is the failure this exists to end. A card
    entry that names a directory matches everything under it, because that is what gets
    written when the work is a subsystem rather than a file (`covers`).
    """
    return [named for named in task.paths if any(covers(named, rel) for rel in delivered)]


def covers(named: str, rel: str) -> bool:
    """Does the path a card names take in the repository path `rel`? The one rule every
    reader of a card's files uses, and every list of repository paths that names a file or
    a folder: the same file, or one under the named folder, compared component by
    component once `./`, a trailing `/` and `..` are read as a path reads them. `.` is
    the whole tree; an empty name takes in nothing.

    Three readers had three rules (card 0041): one took the file alone, so an owner touching
    `src/app.py` under a card of `src` read as idle and the sweep handed the card back; one
    took any name the path contained, so a card of `x.py` covered `src/box.py`.
    """
    named, rel = named.strip(), rel.strip()
    if not named or not rel:
        return False
    named, rel = posixpath.normpath(named), posixpath.normpath(rel)
    return named == "." or rel == named or rel.startswith(named + "/")


def settle_delivered(ctx: GitContext, session_id: str, delivered: list[str],
                     what: str, still_carrying=None) -> list[Task]:
    """Close this session's cards whose files the delivery carried. Returns what closed.

    Not a card the chat is still working under. `still_carrying(card)` names what else of
    the chat's touches the card's files and is not in the trunk: another open pull request,
    another tree with work in it. A card over a piece of work that ships as several pull
    requests was closed by the first of them: a founder's card of 170 files closed on a
    merge that carried six, and every write under it after that was refused as work no card
    claimed, a subagent's in its own tree among them (recorded under 2.12.0). Such a card
    stays in `doing`, with what was delivered and what it waits on written into it.

    Owned by THIS session only, under any id it has had (`held_by`). A sibling's card over
    the same files is its own to close: it may be mid-change on top of what just landed,
    and taking its row off the board is the same lie in the other direction.

    What closed it is written into the card before it moves, because a closure nobody can
    account for is worse than a card left open — the founder reads outcomes, and "who
    decided this was finished" has to be answerable from the file itself.
    """
    if not delivered:
        return []
    closed: list[Task] = []
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for task in held_by(ctx, session_id):
        carried = carried_by(task, delivered)
        # Nor a card reopened over what this delivery carries: that is the work it was reopened
        # over, and closing on it undid the reopen at the end of the turn that made it (#307).
        if not carried or untouched_since_reopened(ctx, task):
            continue
        waits_on = still_carrying(task) if still_carrying else []
        note = _delivery_note(stamp, what, carried, waits_on)
        task.body = f"{task.body}\n\n{note}".strip() if task.body else note
        # A sibling that moved the card since it was read has it now (#343).
        if not _rewritten_if_there(task) or waits_on:
            continue
        landed, _ = complete(ctx, task.id)
        if landed:
            closed.append(landed)
    return closed


def _delivery_note(stamp: str, what: str, carried: list[str], waits_on: list[str]) -> str:
    """The line a delivery writes into a card it carried: closed on it, or what it waits on."""
    if waits_on:
        return (f"[{stamp}] delivered in part — {what} carried {', '.join(carried[:6])}; "
                f"still under this card: {', '.join(waits_on[:6])}.")
    return f"[{stamp}] closed on delivery — {what} carried {', '.join(carried[:6])}."


def wrote_beyond(task: Task) -> list[str]:
    """The files written under `task` that its `paths` do not name, as of now."""
    return [rel for rel in task.also_wrote if not carried_by(task, [rel])]


def note_written(ctx: GitContext, session_id: str, written: list[str]) -> Task | None:
    """Put on the card this session holds each of `written` that no card it holds names. The
    card written, or None.

    A card in `doing` covers any write (`pre-tool`, `_holds_a_card`), so a session whose card
    named its test wrote the code beside it unrefused, and the card still told the siblings
    reading it the test alone (an end-to-end checkup of 2.25.0). Written as it stands, its time
    unmoved: a write is no move of the card's.
    """
    held = held_by(ctx, session_id)
    fresh = [rel for rel in dict.fromkeys(written) if rel and not any(
        carried_by(card, [rel]) or rel in card.also_wrote for card in held)]
    if not held or not fresh:
        return None
    with store.file_lock(store.tier_b(ctx, CLAIM_LOCK)):
        for copy in copies(ctx, held[0].id) or [held[0]]:
            meta, body = _frontmatter(copy.path.read_text(encoding="utf-8", errors="replace"))
            known = _listed(meta.get(ALSO_WROTE, ""))
            _write_as_it_stands(copy.path, {**meta, ALSO_WROTE: _one_line(
                ", ".join(dict.fromkeys([*known, *fresh])))}, body)
    return held[0]


def held_by(ctx: GitContext, session_id: str, doing: list[Task] | None = None) -> list[Task]:
    """The cards this session is holding in `doing`, under any id it has had.

    A session that claims its card in the main checkout and then enters its own tree is a
    second identity there (`sessions.identities`), and the card is still its own. Asked by
    id alone, the gates told it nothing on the board said it was working, and the remedy
    they named — claim it — was refused as a live session's, which was itself.

    `doing`, the cards in `doing` as `load_all` gives them, spares a reader that asks of every
    session a sweep of every tree's ledger for each one.
    """
    return _owned(ctx, session_id, DOING, doing)


def to_take_back(ctx: GitContext, session_id: str, path: str = "") -> Task | None:
    """A card in `doing` this chat holds under an id that is not this session's, naming `path`
    when one is given, that `claim` would hand to this session. None where there is none.

    The id it had in another tree, written by a process the chat has since left: its agent
    claimed the card in the agent's tree before the connection dropped, or the records there
    are from before a restart. A write under that card was refused for having nothing on the
    board, and the refusal named `add` and `update`, a second card for the same work, while
    `claim` of the first said it was held by "live session S-…", which was the chat itself
    (#315, #320, #321). Only a card `claim` would take is named: one a live process of this
    chat holds belongs to a session of its own (decision 0032), and a command the refusal names
    must run as printed (decision 0020).
    """
    from . import hookio, sessions

    harness = hookio.harness_of(session_id, str(ctx.worktree_root))
    if not harness:
        return None
    mine = sessions.identities(ctx, session_id)
    for card in load_all(ctx, DOING):
        if card.owner in mine or not hookio.composed_from(card.owner, harness):
            continue
        if path and not carried_by(card, [path]):
            continue
        if _claimable(ctx, card.id, session_id)[0] is not None:
            return card
    return None


def covering(ctx: GitContext, session_id: str, paths: list[str]) -> Task | None:
    """A card waiting in `next` or `paused` that names one of `paths` (a directory naming all
    beneath it) and that `claim` would hand this session. None where there is none.

    A card a write refused for "nothing on the board" already covered: an agent's write under
    `mobile/src/components/product` was refused, and the refusal sent it to update the card a
    founder's reply had just opened, while the lead's card naming that directory waited in
    `next`, its claim lost behind `| tail -1` (#368).
    """
    if not paths:
        return None
    for state in (NEXT, PAUSED):
        for card in load_all(ctx, state):
            if carried_by(card, paths) and _claimable(ctx, card.id, session_id)[0] is not None:
                return card
    return None


# What a card the gate files for a session says it is done by: the founder's words are all that
# is known when the first write lands, and the session sharpens it with `update` (decision 0145).
GATE_DONE_WHEN = "what the founder asked is done: {said}"


def claim_for(ctx: GitContext, session_id: str, opener: str, statement: str,
              paths: list[str]) -> Task | None:
    """Put a write no card of this session's covers on the board for it, and say which card.

    The card it holds in `doing` names `paths`; else it takes back the card this chat holds
    under another id (`to_take_back`), a waiting card naming them (`covering`) or the card the
    founder's message opened (`opened_for`, `opener` being the harness id), and else files one
    titled from that message, `statement`. A session told to run `claim` ran it, 154 times
    in a month: the gate does it instead and lets the write through (decision 0145). None where
    nothing can be claimed: no message to title a card from, or a card a live sibling holds.
    """
    held = held_by(ctx, session_id)
    if held:
        return note_written(ctx, session_id, paths) or held[0]
    said = _one_line(statement.strip().splitlines()[0])[:120] if statement.strip() else ""
    card = (next(filter(None, (to_take_back(ctx, session_id, path) for path in paths or [""])), None)
            or covering(ctx, session_id, paths)
            or _planned_for(ctx, opened_for(ctx, opener), said, paths))
    if card is None and said:
        card = add(ctx, said, branch=ctx.branch, paths=paths or ["."],
                   done_when=GATE_DONE_WHEN.format(said=said), opened_by=opener)
    taken = claim(ctx, card.id, session_id, ctx.branch)[0] if card is not None else None
    if taken is not None:
        note_written(ctx, session_id, paths)
    return taken


def _planned_for(ctx: GitContext, card: Task | None, said: str, paths: list[str]) -> Task | None:
    """The card a founder's message opened, given the paths and a finish so `claim` takes it."""
    if card is None:
        return None
    named = list(dict.fromkeys([*card.paths, *paths])) or ["."]
    done_when = "" if card.done_when.strip() else GATE_DONE_WHEN.format(said=said or card.title)
    return amend(ctx, card.id, paths=named, done_when=done_when)[0]


def taking_it_back(ctx: GitContext, session_id: str, paths: list[str]) -> str:
    """The lines a refusal over unclaimed work prints in place of `add` and `update`, where this
    chat holds a card naming one of `paths` (any card in `doing`, for no paths) under another id
    (`to_take_back`). "" where it holds none."""
    from . import sessions

    for path in paths or [""]:
        held = to_take_back(ctx, session_id, path)
        if held is not None:
            names = f"names {path}" if path else "is in `doing`"
            return (f"  This chat holds {held.id} under {sessions.called(ctx, held.owner)}, an id "
                    f"it had in another tree or process that is not working now, and the card "
                    f"{names}. Take it back:\n  claude-bp-plan claim {held.id}")
    return ""


def closed_by(ctx: GitContext, session_id: str) -> list[Task]:
    """The cards this session has closed, under any id it has had. `done` keeps the owner
    precisely so this can be asked (#220)."""
    return _owned(ctx, session_id, DONE)


def paused_by(ctx: GitContext, session_id: str) -> list[Task]:
    """The cards this session paused that are paused still, under any id it has had. A
    pause hands the work back and clears the owner, so it is asked by who paused (#264)."""
    from . import sessions

    pausers = sessions.identities(ctx, session_id)
    return [task for task in load_all(ctx, PAUSED) if task.paused_by in pausers]


def _owned(ctx: GitContext, session_id: str, state: str,
           cards: list[Task] | None = None) -> list[Task]:
    """The cards in `state` whose owner is this session by any of its ids."""
    from . import sessions

    owners = sessions.identities(ctx, session_id)
    return [task for task in (load_all(ctx, state) if cards is None else cards)
            if task.owner in owners]


def moved_at(task: Task) -> float:
    """When this card last moved or was amended, in seconds since the epoch, to the second
    its front matter keeps; 0.0 where that cannot be read."""
    try:
        stamp = time.strptime(task.updated_at or task.created_at, "%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError):
        return 0.0
    return float(calendar.timegm(stamp))


def closure_demand(tasks: list[Task]) -> str:
    """Why a finish over delivered work is refused while its cards are still open.

    The backstop for every delivery the plugin did not itself perform: a merge on the
    website, a branch fast-forwarded by hand, a push straight to a trunk. `settle_delivered`
    closes what it can see; this catches the rest, and it is a refusal rather than a note
    because a note is the thing that was already being forgotten.

    `pause` is offered beside `done` and is not a formality. Work can reach the base branch
    and still not be finished — a feature merged behind a flag, a migration merged and not
    yet run — and a gate whose only exit is "declare it done" buys a clean board by making
    the ledger lie.
    """
    listed = "\n".join(f"  - {t.id}  {t.title[:80]}" for t in tasks[:6])
    more = f"\n  ... and {len(tasks) - 6} more" if len(tasks) > 6 else ""
    return (
        "This session's work has reached the base branch and the board still says it is in "
        f"flight:\n{listed}{more}\n"
        "  Every sibling reads `doing` to decide what is safe to touch, so a card over "
        "shipped work is the board claiming a collision that cannot happen.\n"
        f"  claude-bp-plan done {tasks[0].id}\n"
        f'  or, if it shipped without being finished: claude-bp-plan pause {tasks[0].id} '
        '--blocker "<what is still owed>"\n'
        "  Do not ask the founder which — they accepted the work when they accepted the "
        "merge, and this is the half that follows from it."
    )


def release(ctx: GitContext, session_id: str) -> int:
    """Return every task this session held to `next`, in whichever worktree holds it.

    The reaper runs in a surviving session's worktree, but a dead session's task file
    lives in ITS worktree — and scanning only the local ledger, as this used to, left
    the work of every crashed sibling marked in flight forever. That is precisely the
    stuck-board failure the ledger exists to avoid, and the several-worktrees-at-once
    case is the normal one here rather than the exception.
    """
    released = 0
    freed: list[str] = []
    for root in sibling_worktrees(ctx) or [ctx.worktree_root]:
        directory = root / store.TIER_A_DIRNAME / PLAN_DIR / DOING
        if not hostos.is_dir(directory):
            continue
        for path in sorted(directory.glob("[0-9][0-9][0-9][0-9]-*.md")):
            task = _load(path, DOING)
            if task and task.owner == session_id:
                _move_to(path, root / store.TIER_A_DIRNAME / PLAN_DIR / NEXT, task)
                released += 1
                freed.append(task.id)
    if freed:
        _remember_release(ctx, freed, session_id)
    return released


# Who held what, so a session that comes back can be given it back. Tier B, because this
# is coordination state rather than truth about the work: it dies with the clone, and
# losing it costs one manual re-claim rather than a wrong ledger (decision 0001).
RELEASED_FILE = "released-claims.json"


def _remember_release(ctx: GitContext, task_ids: list[str], session_id: str) -> None:
    with store.guarded_json(store.tier_b(ctx, RELEASED_FILE), default={}) as box:
        table = box[0] if isinstance(box[0], dict) else {}
        for task_id in task_ids:
            table[task_id] = {"session_id": session_id, "at": time.time()}
        box[0] = table


def reclaim(ctx: GitContext, session_id: str) -> list[str]:
    """Give a returning session back the work the reaper took from it.

    A process restart — VS Code closed, WSL fell over, a resume after compaction — leaves
    the session id unchanged and the pid dead, so a sibling's reaper releases the claim
    correctly and the session comes back owning nothing. The first Stop then refuses the
    turn for having no task on the board, and the demand it prints suggests filing a NEW
    one, which is how a board grows duplicates of work already on it (#131).

    Through `claim`, which already refuses a task held by a LIVE session — so a returning
    session cannot take back work a sibling picked up, and can take back work a sibling
    picked up and then died holding. A stricter check here was tried and removed: it
    duplicated that rule and got the dead-holder case wrong in the process.

    Each memory is spent whether or not it was used, so a task legitimately re-planned
    weeks later is never silently pulled back into a session that has moved on.

    Matched by the chat, not by the (chat, tree) identity the release was filed under. A
    session claims in its own tree, and the process that resumes it fires SessionStart from
    the main checkout before Claude Code puts it back in the tree: the release named the tree
    identity, the question named the main checkout's, and the card stayed in `next` while the
    chat that held it did the work — then closed it ownerless, so no gate could see it had.
    """
    from . import hookio

    chat = hookio.harness_of(session_id, str(ctx.worktree_root))
    taken: list[str] = []
    with store.guarded_json(store.tier_b(ctx, RELEASED_FILE), default={}) as box:
        table = box[0] if isinstance(box[0], dict) else {}
        mine = [tid for tid, row in table.items()
                if isinstance(row, dict) and _released_by(row.get("session_id"), session_id, chat)]
        for task_id in mine:
            task, _ = claim(ctx, task_id, session_id, ctx.branch)
            if task is not None:
                taken.append(task_id)
            table.pop(task_id, None)
        box[0] = table
    return taken


def _released_by(holder: object, session_id: str, chat: str) -> bool:
    """Was a released claim this chat's, in this tree or any other it has worked in?"""
    from . import hookio

    if not isinstance(holder, str) or not holder:
        return False
    return holder == session_id or (bool(chat) and hookio.composed_from(holder, chat))


def _move_to(path: Path, target_dir: Path, task: Task) -> None:
    """Rename a task file within the worktree that owns it, not the caller's."""
    store.ensure_dir(target_dir)
    meta, body = _frontmatter(path.read_text(encoding="utf-8", errors="replace"))
    # Everything, not just the title. Reclaiming a crashed session's task rewrote the
    # document without its files, its finish condition or its relations — handing the
    # next session the thin task the ledger exists to prevent, at the exact moment it
    # has least context.
    updated = _render(
        task.id, meta.get("title", task.title), NEXT, "", meta.get("branch", ""), body,
        [p.strip() for p in meta.get("paths", "").split(",") if p.strip()],
        meta.get("source", ""), meta.get("done_when", ""), "", meta.get("created_at", ""),
        _ids(meta.get("after", "")), _ids(meta.get("with", "")),
        opened_by=meta.get(OPENED_BY, ""),
        reopened_over=_listed(meta.get(REOPENED_OVER, "")),
        also_wrote=_listed(meta.get(ALSO_WROTE, "")),
    )
    store.atomic_write(target_dir / path.name, updated, mode=0o644)
    if target_dir / path.name != path:
        path.unlink(missing_ok=True)


def summary(ctx: GitContext) -> dict[str, int]:
    counts = {state: 0 for state in STATES}
    for task in load_all(ctx):
        counts[task.state] = counts.get(task.state, 0) + 1
    return counts


def _section(heading: str, tasks: list[Task], note) -> list[str]:
    """One block of the board, or nothing when its state is empty."""
    if not tasks:
        return []
    return [heading] + [f"  - {t.id} {t.title[:80]}{note(t)}" for t in tasks]


def _paused_section(paused: list[Task], limit: int) -> list[str]:
    """The board's PAUSED lines: the few set down last, and how many there are. Listed whole, a
    founder's 132 paused cards, the oldest first, took the board's budget at every session start
    and after every compaction, and NEXT, which is what a session can begin, was cut off behind
    them. What they wait on is said once where it is the same for every card shown: a sweep's own
    blocker on four cards was a quarter of the plan's bytes on a founder's board (#393)."""
    heading = "PAUSED:" if len(paused) <= limit else (
        f"PAUSED ({len(paused)}; the {limit} set down last, `claude-bp-plan list` for all):")
    shown = sorted(paused, key=moved_at, reverse=True)[:limit]
    shared = {task.blocker[:60] for task in shown}
    if len(shown) < 2 or len(shared) != 1:
        return _section(heading, shown, lambda task: f" [waiting: {task.blocker[:60]}]")
    each = f"each waiting: {shared.pop()}"
    heading = f"{heading[:-2]}; {each}):" if heading.endswith("):") else f"PAUSED, {each}:"
    return _section(heading, shown, lambda task: "")


def render_for_board(ctx: GitContext, limit: int = 4) -> str:
    """The plan, compressed for injection.

    Deliberately shows `doing` before `next`: what is in flight right now is what a
    session must not collide with, and what is next is merely useful.
    """
    doing = load_all(ctx, DOING)
    upcoming = load_all(ctx, NEXT)[:limit]
    paused = load_all(ctx, PAUSED)
    done = summary(ctx)[DONE]
    # `paused` belongs in this test. Without it a repository whose only work is blocked
    # rendered an empty board — the one state where the reader most needs to be told
    # something, reported as nothing at all.
    if not doing and not upcoming and not paused and not done:
        return ""

    lines: list[str] = []
    lines += _section(
        "IN FLIGHT:", doing, lambda task: f" [{activity(ctx, task) or 'unclaimed'}"
        + (f"; also wrote {', '.join(wrote_beyond(task)[:3])}" if wrote_beyond(task) else "")
        + "]")
    # Separated from NEXT deliberately: these are not work to pick up, they are work
    # waiting on something, and mixing them sends sessions at tasks that cannot move.
    lines += _paused_section(paused, limit)
    lines += _section("NEXT:", upcoming, lambda task: "")
    if done:
        # Shown even when nothing is in flight. A board that goes blank the moment work
        # finishes throws away the answer to "what has already been done here".
        lines.append(f"({done} done)")
    return "\n".join(lines)
