"""A pull request is an obligation, not a notification.

The failure this closes was described from a real repository: the session and the founder
agree on a change, the session opens a pull request, and then it stops — waiting for an
approval nobody asked it to wait for. The PR sits there. The session ends. Nothing in the
repository remembers it, so the next session does not pick it up either, and the work is
finished in every sense except the one that matters.

So opening a pull request records an obligation, and the obligation is discharged in
exactly one of two ways:

* **Merged.** The default. A session that opened a PR whose branch passes the final check
  merges it itself. There is no approval step, because there is no reviewer — that is the
  operating mode this whole plugin is built for.
* **Handed to the founder, with the blockers named.** If the final check finds something,
  the merge is REFUSED and the founder is told what and why.

The second half of that is the part with teeth, and it is deliberately not "fix it and
merge". A model asked to get a branch green at merge time will get it green, and the way
it does that is the founder's decision, not the model's: deleting an assertion, widening a
tolerance, or reverting the change that surfaced the problem all satisfy the letter. So
the gate refuses the merge and stops there. Whether to fix, and how, goes back to the
human who has to live with the answer.

Every check here is local and free — git state and the evidence ledger. Nothing on the tool-call path calls the network: that runs inside a
PreToolUse hook, and a gate that costs a round trip on every tool call is a gate that gets
switched off. The one question put to GitHub is the Stop gate's, once per branch, before it
says a pull request is missing (`missing`).

A draft is paused work. It is on the board, and nothing here asks for it, pushes it toward
a merge, or lets a `+merge` said about other work reach it until it is marked ready.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Sequence

from . import config, shellcmd, store
from .gitctx import GitContext

PR_FILE = "pull-requests.jsonl"

OPEN = "open"
MERGED = "merged"
CLOSED = "closed"

# An obligation older than this is not an obligation, it is archaeology — the pull request
# was almost certainly merged or closed on the website and nothing here was told. Bounded
# on the same grounds as open items are: a warning nothing can clear teaches the founder
# to ignore the surface it appears on.
MAX_AGE_SECONDS = 30 * 24 * 3600

# Past this size the log is rewritten as one row per branch it still has a use for. A row is
# appended on every open, number, draft and settlement, so one clone's log held 1,016 rows
# for 281 branches, and every gate that asks about a pull request reads it whole.
COMPACT_BYTES = 128 * 1024
# How long a settled record outlives its settlement. It answers "has this branch had one?",
# which spares a branch merged long ago a demand for another, and names a merged number in a
# refusal; past three months it does neither for a branch anyone is still on.
SETTLED_KEPT_SECONDS = 90 * 24 * 3600

# How GitHub writes a merge into the trunk's history: a squash's subject ends in the pull
# request's number, `Title (#123)`, and a merge commit's starts `Merge pull request #123 from`.
_SQUASHED = re.compile(r"\(#(\d+)\)\s*$")
_MERGE_COMMIT = re.compile(r"^Merge pull request #(\d+) from ")

# Tool names, whatever server they arrive from. Claude Code exposes the same GitHub tools
# under differently-cased prefixes in one session, so the server segment is not matched.
_OPENS_TOOL = re.compile(r"(?:^|__)create_pull_request$")
# Turning auto-merge on is a merge the founder is not there for when it happens, the tool's
# spelling of `gh pr merge --auto`, and it went through on nobody's word.
_MERGES_TOOL = re.compile(r"(?:^|__)(?:merge_pull_request|enable_pr_auto_merge)$")
_AUTO_MERGES_TOOL = re.compile(r"(?:^|__)enable_pr_auto_merge$")

# The CLI spellings. `gh pr create` and `gh pr merge` reach exactly the same API, and a
# gate that watches only the structured tool is one an agent walks past on its first
# `Bash` call — which is how the credential check was walked past before it read heredocs.
# Kept as the fallback for a line the tokeniser cannot read. On a parseable line the
# decision is made on the PROGRAM being run, because these patterns matched text: `echo`
# of the invocation, `grep` for it in documentation, and a script carrying it as a JSON
# payload were all refused as merges — so the tool for investigating this gate was blocked
# by this gate (#76). Reading is not doing and quoting is not doing.
_OPENS_SHELL = re.compile(r"\bgh\s+pr\s+create\b")
_MERGES_SHELL = re.compile(r"\bgh\s+pr\s+merge\b(?:\s+(?P<number>\d+))?")

# Closing without merging, the discharge nothing recorded: `CLOSED` was defined and never
# written, so a pull request closed and its branch deleted stayed OPEN on every board for the
# thirty days `outstanding` keeps a record, as "ready to merge". The structured tool has no
# close of its own; it is `update_pull_request` with `state: closed`.
_CLOSES_TOOL = re.compile(r"(?:^|__)update_pull_request$")
# Reading one pull request merges nothing. It puts that one in front of the founder (#276).
_READS_TOOL = re.compile(r"(?:^|__)pull_request_read$")
_CLOSES_SHELL = re.compile(r"\bgh\s+pr\s+close\b(?:\s+(?P<number>\d+))?")

# Marked ready for review, or turned back into a draft with `--undo`. The structured tool
# does both through the same `update_pull_request`, with `draft: false` or `draft: true`.
_READIES_SHELL = re.compile(r"\bgh\s+pr\s+ready\b(?:\s+(?P<number>\d+))?")

# The flags of `gh pr close` and `gh pr ready` that take a value, so the value is not read
# as the pull request they name.
_FLAGS_WITH_VALUES = ("-c", "--comment", "-R", "--repo")

# The short flags of `gh pr create` that take no value, and so can share one dash with `-d`.
_CREATE_SWITCHES = frozenset("defw")

# The flags of `gh pr merge` that take a value, as gh 2.89 documents them
# (cli.github.com/manual/gh_pr_merge). Read as the pull request, `-t 5 48` merged #5.
_MERGE_VALUE_FLAGS = frozenset({"-A", "--author-email", "-b", "--body", "-F", "--body-file",
                                "--match-head-commit", "-t", "--subject", "-R", "--repo"})
_MERGE_VALUE_LETTERS = "AbFtR"

# `gh api` merging: the REST endpoint written to with PUT, or the GraphQL mutations.
#
# The number is whatever stands between the slashes: `pulls/$PR/merge` merged, and read for
# digits it was no merge. `repos/<owner>/<repo>/merges` is the other endpoint that merges, one
# branch into another with no pull request at all, and `gh api` posts as soon as it is given a
# field.
_API_MERGE_PATH = re.compile(r"(?:^|/)pulls/[^/\s]+/merge/?$")
_API_MERGE_ENDPOINT = re.compile(r"\bpulls/[^/\s\"']+/merge\b")
_API_BRANCH_MERGE = re.compile(r"(?:^|/)repos/[^/\s]+/[^/\s]+/merges/?$")
_API_BRANCH_MERGE_ENDPOINT = re.compile(r"\brepos/[^/\s\"']+/[^/\s\"']+/merges\b")
_API_FIELDS = frozenset({"-f", "-F", "--field", "--raw-field", "--input"})
_API_MERGE_MUTATION = re.compile(r"\b(?:mergePullRequest|enablePullRequestAutoMerge)\b")


def _gh_subcommand(command: str, verb: str, pattern: "re.Pattern[str]", any_shape: bool = False):
    """The argv of `gh pr <verb>` in this line, or None; with `any_shape`, also inside a group,
    a subshell, an `if`, a loop or a `case` (`shellcmd.commands_in_any_shape`).

    Returns the regex match instead when the line cannot be tokenised — an unparseable
    line must not be a line that walks past the gate, so the old behaviour is what a
    failure falls back to.
    """
    from . import shellcmd

    parsed = shellcmd.commands_in_any_shape(command) if any_shape else shellcmd.commands(command)
    if not parsed:
        return pattern.search(command)
    found = shellcmd.runs(command, "gh", "pr", verb, any_shape=any_shape)
    return found[0] if found else None


def _records(ctx: GitContext) -> dict[str, dict[str, Any]]:
    """The latest record per branch. Append-only, so a later row supersedes."""
    latest: dict[str, dict[str, Any]] = {}
    for row in store.read_jsonl(store.tier_b(ctx, PR_FILE)):
        if isinstance(row, dict) and row.get("branch"):
            latest[str(row["branch"])] = row
    return latest


# The local branch a pull request was opened from, on a record filed under the head GitHub opened
# it on where the two are named otherwise. `git push -u origin tmp/x:fix/y` and `gh pr create`
# opens the pull request on `fix/y`: filed under `tmp/x`, it read as closed once `tmp/x` was
# deleted, while GitHub still had it open, and no `+merge` could name it again (#325, decision
# 0095).
LOCAL = "local"

# The commit a pull request's branch stood at when it was settled as merged: what it took in. A
# squash leaves nothing of it in the trunk's history, and the branch goes with the sweep, while
# the branches merged into it locally stay `--no-merged` and read as work that never arrived (#514).
MERGED_HEAD = "merged_head"
_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# The heads of merged pull requests no record here keeps: aged out of the log
# (`SETTLED_KEPT_SECONDS`), or listed merged by GitHub with no record at all. A branch inside one
# arrived however long ago, and the start named build/1.4.0, inside #963, as abandoned (#522).
# Kept while git has them off the trunk: a squash's head goes with git's collection.
MERGED_HEADS_FILE = "pull-requests-merged-heads.json"

# How a record left the board, where that says nothing of GitHub: its branch went from this clone.
SETTLED_BY = "settled_by"
GONE = "branch gone"


def _record_of(ctx: GitContext, branch: str) -> dict[str, Any] | None:
    """The record about `branch`: filed under it, or opened from it as the local branch of a pull
    request GitHub has under another name. None when none is.

    Every gate here asks about the branch a tree has checked out, and a record is filed under
    GitHub's head: both names find it. An open one before a settled one, then the one filed
    under the name, then the newest opening.
    """
    records = _records(ctx)
    about = [(row.get("state") == OPEN, name == branch, float(row.get("opened_at") or 0), name)
             for name, row in records.items() if name == branch or row.get(LOCAL) == branch]
    return records[max(about)[3]] if about else None


def local_branch(record: dict[str, Any]) -> str:
    """The branch of this clone a record's pull request was opened from: what its review
    findings and its commits are filed and found under here."""
    return str(record.get(LOCAL) or record.get("branch") or "")


def _filed_names(ctx: GitContext) -> set[str]:
    """Every branch name a record answers to: the one it is filed under, and the one it was
    opened from."""
    records = _records(ctx)
    return set(records) | {str(row[LOCAL]) for row in records.values() if row.get(LOCAL)}


def _write(ctx: GitContext, record: dict[str, Any]) -> None:
    store.append_jsonl(store.tier_b(ctx, PR_FILE), record, locked=True)
    compact(ctx, COMPACT_BYTES)


def compact(ctx: GitContext, past_bytes: int = 0) -> int:
    """Rewrite the log as one row per branch it still has a use for, once it is larger than
    `past_bytes`. How many rows went. The head of a merged record that aged out stays behind in
    `MERGED_HEADS_FILE`."""
    aged: list[str] = []
    went = store.compact_jsonl(store.tier_b(ctx, PR_FILE), lambda rows: _of_use(rows, aged),
                               past_bytes)
    if aged:
        keep_merged_heads(ctx, aged)
    return went


def _of_use(rows: list[Any], aged_heads: list[str] | None = None) -> list[Any]:
    """The latest row of each branch, unless it is past `_aged`; the head of each merged one
    that is goes into `aged_heads`."""
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        if isinstance(row, dict) and row.get("branch"):
            latest[str(row["branch"])] = row
    now = time.time()
    kept = []
    for row in latest.values():
        if not _aged(row, now):
            kept.append(row)
        elif aged_heads is not None and row.get("state") == MERGED and _merged_head(row):
            aged_heads.append(_merged_head(row))
    return kept


def _merged_head(record: dict[str, Any]) -> str:
    """The head `record` kept as it was settled merged, "" where it kept none."""
    head = str(record.get(MERGED_HEAD) or "")
    return head if _SHA.fullmatch(head) else ""


def keep_merged_heads(ctx: GitContext, heads: list[str]) -> int:
    """`heads` added to `MERGED_HEADS_FILE`, which then keeps only the heads git still has and
    the trunk does not hold: a branch inside one the trunk holds is merged already. How many it
    keeps. Two git calls."""
    wanted = {head for head in [*_kept_merged_heads(ctx), *heads] if _SHA.fullmatch(head)}
    off = _off_the_trunk(ctx, wanted)
    kept = wanted & off if off is not None else wanted
    store.write_json(store.tier_b(ctx, MERGED_HEADS_FILE), sorted(kept))
    return len(kept)


def _off_the_trunk(ctx: GitContext, heads: set[str]) -> set[str] | None:
    """Every commit git has that `heads` reach and the trunk does not; None where git cannot say."""
    from .gitctx import _run, trunk

    try:
        into = trunk(ctx).remote
        return set(_run(["rev-list", "--ignore-missing", *sorted(heads),
                         *(["--not", into] if into else [])], ctx.worktree_root, check=False).split())
    except (OSError, subprocess.SubprocessError):
        return None


def _kept_merged_heads(ctx: GitContext) -> list[str]:
    kept = store.read_json(store.tier_b(ctx, MERGED_HEADS_FILE), default=[])
    return [str(head) for head in kept if _SHA.fullmatch(str(head))] if isinstance(kept, list) else []


def _aged(record: dict[str, Any], now: float) -> bool:
    """An open record older than any obligation `outstanding` reads, or a settled one kept
    `SETTLED_KEPT_SECONDS` past its settlement."""
    if record.get("state") == OPEN:
        return now - float(record.get("opened_at") or 0) >= MAX_AGE_SECONDS
    settled = float(record.get("settled_at") or record.get("opened_at") or 0)
    return now - settled >= SETTLED_KEPT_SECONDS


def opened(ctx: GitContext, branch: str, base: str, session_id: str,
           number: int = 0, url: str = "", draft: bool = False, into: str = "",
           local: str = "") -> None:
    """Record that this branch now has a pull request waiting on it.

    Recorded when the call is ALLOWED to proceed rather than after it returns, because a
    PreToolUse hook never sees the result. An obligation for a call that then failed is
    the cost of that, and it is a bounded one: the Stop gate hands it to the founder once
    and never blocks on it again.

    The number is this call's or none. A settled record's number belongs to the pull
    request that was merged or closed, and a branch that carries on gets a NEW one: carried
    over, it put "#41" on the board for #42, and a merge of #42 was judged against a number
    that no longer named anything open.

    `draft` is whether it was opened as one, which is what keeps paused work out of every
    demand until `redraft` hears it was marked ready (#239). And the board stops saying
    this branch has no pull request.

    `into` is the base the call named, `base` where it named none. `base` is what a merge is
    judged against, the trunk where a hook filed it before GitHub said otherwise; `into` is only
    where the founder's word goes when GitHub closes a stack's pull request (`_carried`).

    `branch` is the head GitHub opens it on, and `local` the branch of this clone it was opened
    from where that is named otherwise (#325).
    """
    existing = _records(ctx).get(branch, {})
    # One open past every obligation is no pull request anybody waits on, and it hid the one
    # opened now from every board for as long as it stayed in the log.
    if existing.get("state") == OPEN and not _aged(existing, time.time()):
        return
    record = {
        "branch": branch,
        "base": base,
        "number": number,
        "url": url,
        "session_id": session_id,
        "opened_at": time.time(),
        "state": OPEN,
        "draft": draft,
        "handed_off_at": 0.0,
        "into": into or base,
        **({LOCAL: local} if local else {}),
    }
    carried = _carried(ctx, existing, into or base)
    _write(ctx, {**record, MERGE_ACCEPTED_ON: carried} if carried else record)
    if carried:
        _pool_instead(ctx, _entry(existing), _entry(record))
    # The demand was made on the branch checked out, which is the local one (#325).
    close_answered(ctx, local or branch)


# The commit a pull request's branch stood at when the founder's `+merge` named it. GitHub closes
# a pull request whose base branch is deleted, as merging the one below it in a stack does, and
# the same branch and commit are then opened as a new one: what the founder looked at, under a
# number the word never named (#293).
MERGE_ACCEPTED_ON = "merge_accepted_head"
# And the pull request's diff at that commit, as `mergecheck.patch_of` names it: the word holds
# across a rebase or a base merge that leaves the diff as it was, and not across a code change
# (decision 0120).
MERGE_ACCEPTED_PATCH = "merge_accepted_patch"


def _carried(ctx: GitContext, existing: dict[str, Any], into: str) -> str:
    """The commit the founder's word was said about, where it carries from `existing` to a pull
    request opened now on its branch into `into`; "" where it does not.

    It carries from one closed, that the word still names, opened into another branch, whose own
    stands at the commit it stood at when they said it. GitHub closes a pull request whose base
    branch is deleted and never reopens it, so the same work comes back into another branch. One
    into the same branch is what a branch opens once its pull request merged where nothing here
    heard it, or once the founder closed it, and either reads as closed: new to them (#279). A
    branch that moved since the word is new work as well, and so is one whose record never said
    what it was opened into.
    """
    head = str(existing.get(MERGE_ACCEPTED_ON) or "")
    was = str(existing.get("into") or "")
    if existing.get("state") != CLOSED or not head or not was or was == into:
        return ""
    if _entry(existing) not in _pool(ctx):
        return ""
    return head if _tip(ctx, str(existing.get("branch") or "")) == head else ""


def _pool_instead(ctx: GitContext, old: str, new: str) -> None:
    """Put `new` in the pool of the founder's word where `old` is."""
    pooled = [new if entry == old else entry for entry in _pool(ctx)]
    config.record_switches(ctx, {config.MERGE_POOL: " ".join(pooled)})


def _tip(ctx: GitContext, branch: str) -> str:
    """The commit `branch` stands at as its pull request has it: the remote's copy where this
    clone has one, its own otherwise. "" where git cannot say."""
    from .gitctx import _status

    for ref in (f"refs/remotes/origin/{branch}", f"refs/heads/{branch}"):
        code, found = _status(["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
                              ctx.worktree_root)
        if code == 0 and found:
            return found
    return ""


def drafted(tool_name: str, command: str, tool_input: dict[str, Any]) -> bool:
    """Does this call open its pull request as a draft?

    `draft: true` on the structured tool; `-d` or `--draft` on `gh pr create`, including a
    `-d` sharing its dash with the other switches, which is how `gh` reads `-fd`.
    """
    if _OPENS_TOOL.search(tool_name):
        return tool_input.get("draft") is True
    from . import shellcmd

    return any(
        _is_draft_flag(token)
        for argv in shellcmd.runs(command, "gh", "pr", "create", any_shape=True)
        for token in argv[3:]
    )


def _is_draft_flag(token: str) -> bool:
    if token in ("--draft", "--draft=true"):
        return True
    if not token.startswith("-") or token.startswith("--"):
        return False
    for letter in token[1:]:
        if letter == "d":
            return True
        if letter not in _CREATE_SWITCHES:
            return False
    return False


def number_in(payload: Any) -> int:
    """The pull request number in whatever a create call answered with, or 0.

    Two shapes reach this from one event: a structured tool returns an object, and
    `gh pr create` prints the URL on stdout. Both end in `/pull/<n>`, so the URL is the
    reliable half and a `number` field is taken when it is there.
    """
    if isinstance(payload, dict):
        found = payload.get("number")
        if isinstance(found, int) and found > 0:
            return found
    text = payload if isinstance(payload, str) else store.dumps(payload)
    match = re.search(r"/pull/(\d+)", str(text))
    return int(match.group(1)) if match else 0


def learn_number(ctx: GitContext, branch: str, number: int) -> bool:
    """Fill in the number of an obligation already on record. True when it landed.

    The number is the only thing that makes "is this merge about this branch?" decidable
    without a network call, and the request that opens a pull request does not carry it.

    Another number is another pull request. GitHub keeps one open per head and base, so the
    one on record has been merged or closed by then, somewhere no hook here heard it: its
    record is settled, and the new one is filed as opened now. Stamped onto the old record,
    the new number inherited when that had been opened, and with it the founder's word: a
    `+merge` said for #279 merged #280, which nobody had shown them. Pinning the first number
    was tried before and taken back out, since it judged merges against a pull request that
    no longer existed.
    """
    record = _records(ctx).get(branch)
    if not record or record.get("state") != OPEN or number <= 0:
        return False
    if int(record.get("number") or 0) not in (0, number):
        settle(ctx, branch, CLOSED)
        return False
    if int(record.get("number") or 0) != number:
        _write(ctx, {**record, "number": number})
    return True


# How long a pull request whose number nothing here heard is asked of GitHub at each Stop on
# its branch. Past it, a creation that never reached GitHub is not asked about again.
NUMBER_ASKED_FOR_SECONDS = 30 * 60


def learn_missing_number(ctx: GitContext, branch: str) -> int:
    """The number of this branch's open pull request when no hook here heard it, asked of
    GitHub. The number learned, or 0.

    `gh pr create` behind a `git push` whose hook runs the suite takes longer than Claude Code
    waits, the call goes to the background, and the result the hook reads carries no URL:
    twelve of twenty-two of one clone's pull requests without a number were opened that way.
    Without it the founder's word cannot name the pull request and the trunk's history cannot
    settle it. Asked from the Stop gate, after the turn, only for the branch it stands on.
    """
    record = _record_of(ctx, branch) or {}
    if not _number_unheard(record):
        return 0
    # Asked by the head GitHub has it under, which is what the record is filed under (#325).
    head = str(record["branch"])
    listed = on_github(ctx, head)
    if listed is None:
        return 0
    number = _number_against(listed, str(record.get("base") or ""))
    if number and learn_number(ctx, head, number):
        return number
    if time.time() - float(record.get("opened_at") or 0) > NUMBER_ASKED_FOR_SECONDS:
        _write(ctx, {**record, "number_asked_at": time.time()})
    return 0


def not_on_github_yet(ctx: GitContext, record: dict[str, Any]) -> bool:
    """A record with no number that GitHub, asked, lists no open pull request for: nothing has
    reached GitHub to merge or to report on. The opening failed (the `git push` before it was
    refused by its hook) or is still running in the background; either way the record waits
    for its number and the Stop gate says nothing of it. Said as "open and cannot be merged",
    a founder was told about a pull request that did not exist (2.22.2).
    """
    if _as_number(record.get("number")):
        return False
    return on_github(ctx, str(record.get("branch") or "")) == []


def _number_against(listed: list[dict[str, Any]], base: str) -> int:
    """The number of the pull request GitHub listed against `base`, any base where none is
    on record; 0 when it listed none."""
    return next((_as_number(row.get("number")) for row in listed
                 if not base or row.get("baseRefName") == base), 0)


def _number_unheard(record: dict[str, Any]) -> bool:
    """An open record whose number nothing here learned, and that GitHub was not given up on."""
    return (record.get("state") == OPEN and not _as_number(record.get("number"))
            and not record.get("number_asked_at"))


def settle(ctx: GitContext, branch: str, state: str, by: str = "", head: str = "") -> None:
    """Discharge the obligation — merged, or closed without merging. `by` says how, where that
    is not GitHub's word or the trunk's (`GONE`). Its hand-off leaves the board with it, and
    merged, the freezes of its branch (`freeze.merged`): by this gate, on GitHub's page or by
    `--auto`. `head` is the one GitHub merged, kept over the branch's ref where it is given."""
    from . import freeze

    record = _record_of(ctx, branch)
    if record and record.get("state") == OPEN:
        if state != MERGED:
            head = ""
        elif not _SHA.fullmatch(head):
            head = _head_at_merge(ctx, record)
        _write(ctx, {**record, "state": state, "settled_at": time.time(),
                     **({SETTLED_BY: by} if by else {}), **({MERGED_HEAD: head} if head else {})})
        _close_hand_offs(ctx, {branch, local_branch(record)})
        if state == MERGED:
            freeze.merged(ctx, local_branch(record))


def _head_at_merge(ctx: GitContext, record: dict[str, Any]) -> str:
    """The commit `record`'s branch stands at as it is settled merged (`_tips`), "" where git has
    none or cannot say: settling never fails on it."""
    try:
        return _tips(ctx, [record]).get(str(record.get("branch") or ""), "")
    except (OSError, subprocess.SubprocessError):
        return ""


# How the board item the Stop gate files at a hand-off begins, the branch after it.
HANDED_OFF = "PULL REQUEST open on "


def post_hand_off(ctx: GitContext, branch: str, problems: list[str], session_id: str) -> None:
    """The board's item for the handed-off pull request of `branch`, saying what stands in its
    way as `problems` says, in place of the one it said before."""
    from . import board

    _close_hand_offs(ctx, {branch})
    board.add_open_item(
        ctx, item_id=f"pr-{branch}-{int(time.time())}",
        text=(f"{HANDED_OFF}{branch}: "
              + (f"blocked by {problems[0][:150]}" if problems else "ready to merge")),
        branch=branch, session_id=session_id, subject_paths=[])


def _close_hand_offs(ctx: GitContext, branches: set[str]) -> int:
    """Close the hand-off items the board carries for `branches`. How many.

    Filed once at the hand-off and closed by nothing: the board said "PULL REQUEST open on
    feat/work-9db63f15: ready to merge" minutes after that pull request merged, and on every
    start for the fourteen days an item is kept.
    """
    from . import board

    closed = 0
    for item in board.open_items(ctx, with_provenance=False, limit=None):
        if item.get("branch") in branches and str(item.get("text", "")).startswith(HANDED_OFF):
            board.close_open_item(ctx, str(item["id"]))
            closed += 1
    return closed


def close_settled_hand_offs(ctx: GitContext) -> int:
    """Close every hand-off item whose branch has no open pull request on record. How many."""
    from . import board

    live = {name for row in outstanding(ctx)
            for name in (str(row.get("branch") or ""), local_branch(row))}
    settled = {str(item.get("branch") or "")
               for item in board.open_items(ctx, with_provenance=False, limit=None)
               if str(item.get("text", "")).startswith(HANDED_OFF)} - live
    return _close_hand_offs(ctx, settled) if settled else 0


def landed(ctx: GitContext, record: dict[str, Any], by_content: bool = True) -> bool:
    """Has this record's work already reached the trunk, whatever happened to the record?

    Nothing here watches GitHub. The obligation is discharged by `settle`, which is
    reached from the one merge this session performs — so a pull request merged from the
    website, from another clone, or by `gh pr merge` in a shell this gate could not parse
    leaves a record saying OPEN forever. The founder then gets the Stop demand for a pull
    request that was merged and whose branch was deleted, told to report a merge that had
    already happened (#205).

    Two answers. An ANCESTOR test settles an ordinary merge exactly, which is what the merge
    the plugin names does (`--merge`, card 0148). A SQUASH rewrites the commits, so the branch
    tip is an ancestor of nothing — and squash is what a repository whose trunk requires linear
    history, or one merged on the website or from another clone, does. For that, the question
    is asked of the CONTENT: every file this branch delivers is byte-identical to what the
    trunk holds.

    Deliberately conservative in three ways, because settling an obligation that is really
    open costs the founder the one reminder they get. The content test is only asked of
    the tree standing on that branch, since `evidence.landed` reads THIS checkout's HEAD;
    a branch that delivers no file is never settled by it; and a partial match settles
    nothing. What it cannot distinguish — somebody else landing this exact content — is
    the work reaching the trunk either way, which is what the obligation was about.
    `by_content` False asks the ancestor test alone.
    """
    from . import evidence
    from .gitctx import is_ancestor, trunk

    branch = local_branch(record)
    if not branch:
        return False
    base = str(record.get("base") or "") or "main"
    work = _work_of(ctx, record, branch)
    for into in dict.fromkeys(ref for ref in (f"origin/{base}", trunk(ctx).remote) if ref):
        if is_ancestor(ctx, work, into):
            return True
    if not by_content or branch != ctx.branch:
        return False
    delivered = delivered_paths(ctx, base, branch)
    return bool(delivered) and len(evidence.landed(ctx, delivered)) == len(delivered)


def _work_of(ctx: GitContext, record: dict[str, Any], branch: str) -> str:
    """The record's work as this clone has its branch; once that is gone, as the remote has the
    head GitHub opened it on, which is what the pull request holds (#325)."""
    from .gitctx import _status

    if _status(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], ctx.worktree_root)[0]:
        return f"origin/{record.get('branch')}"
    return branch


def reconcile(ctx: GitContext, branch: str = "") -> list[str]:
    """Settle every open record whose work is already on the trunk, or whose branch is gone.
    The branches settled.

    Called by the surfaces that ACT on an open pull request — the Stop gate and the status
    line — rather than from `outstanding`, so reading the board never writes to it. The
    content test runs for one branch when named, because the Stop gate only ever asks about
    the one it is standing on, and `landed`'s content test can only answer for that tree. The
    ancestor test runs for every record: it answers the same from any tree, and a session that
    merged its pull request with a merge commit naming no number and went on to its next branch
    left the last one open.

    A branch this clone no longer has anywhere — not as a branch, not as a remote-tracking
    ref — is asked of every record, because that answer is the same from any tree. It is
    what a pull request closed on the website, or merged there with its branch deleted,
    leaves behind: a nine-day-old record for a deleted branch was on every session start as
    "no movement" and on the board as "ready to merge", and nothing could clear it. What it
    cannot tell apart is a branch that only ever existed on GitHub and was never fetched.

    That answer takes the record off the board and says nothing of GitHub, so it is settled
    as `GONE`, which no word takes for a pull request that cannot merge (`_settled_numbers`).
    A local branch deleted under a pull request GitHub still had open on another name settled
    it as closed, and the founder's `+merge` naming it was refused over that (#325, decision
    0095). Gone means gone under both: the head it is filed under, and the branch it was opened
    from.

    So is the number GitHub writes into the trunk's history when it merges one, which is the
    one answer a squash-merged branch that is still here gives (`_merged_by_number`).
    """
    from .gitctx import known_branches

    settled: list[str] = []
    live = outstanding(ctx)
    present = known_branches(ctx) if live else None
    merged = _merged_by_number(ctx, live)
    for record in live:
        name = str(record.get("branch") or "")
        if _as_number(record.get("number")) in merged:
            settle(ctx, name, MERGED)
        elif present is not None and not {name, local_branch(record)} & present:
            settle(ctx, name, CLOSED, by=GONE)
        elif landed(ctx, record, by_content=not branch or branch in (name, local_branch(record))):
            settle(ctx, name, MERGED)
        else:
            continue
        settled.append(name)
    return settled


def closed_as_gone(ctx: GitContext) -> int:
    """Mark as `GONE` each record an older `reconcile` closed because its branch had gone from
    this clone, where nothing else says GitHub closed it. How many.

    Those carry no mark, and every closed record whose number is known, whose branch this clone
    has under neither name and whose number the trunk does not name as merged is read as one:
    that is all the old rule looked at. A pull request a session closed with `gh pr close` and
    then deleted the branch of reads the same, and a word may name it again, to a merge GitHub
    refuses (#325).
    """
    from .gitctx import known_branches

    records = list(_records(ctx).values())
    unmarked = [row for row in records if row.get("state") == CLOSED
                and not row.get(SETTLED_BY) and _as_number(row.get("number"))]
    present = known_branches(ctx) if unmarked else None
    if present is None:
        return 0
    merged = _merged_by_number(ctx, unmarked)
    gone = [row for row in unmarked if not {str(row["branch"]), local_branch(row)} & present
            and _as_number(row.get("number")) not in merged]
    for row in gone:
        _write(ctx, {**row, SETTLED_BY: GONE})
    return len(gone)


# When the Stop last asked GitHub about each number: the next it asks is the one asked longest ago.
ASKED_FILE = "pull-requests-asked.json"
# A `gh` that did not answer in time: the Stop asks nothing for this long after, so a network that
# hangs costs one deadline and not one every Stop. A call that fails at once is tried again.
_HUNG = "hung_at"
_HUNG_SECONDS = 15 * 60.0


def ask_github_once(ctx: GitContext) -> str:
    """After `reconcile`, ask GitHub about one open numbered record the trunk left unsettled, by
    its number, and settle it as merged where GitHub says MERGED. The branch settled, or "".

    The trunk cannot see every merge: #471 was merged by GitHub when its head reached main
    through a release branch's merge that names no number, its remote branch deleted and this
    clone's branch on a sibling commit that never did, and the founder's `+merge` went on naming
    it (card 0124). By number, never by head: a branch outlives its pull request, and asked by
    the branch GitHub answers about the last one on it. One call at most, the record asked
    longest ago, so a Stop costs one look and every record is asked in its turn. The record of
    the branch the Stop stands on only once the remote has let go of its head
    (`_the_remote_let_go_of`): until then this Stop hands it off and looks for it on GitHub
    itself (`missing`), and the content test answers for it. Only MERGED settles: closed, a
    failed call or no `gh` changes nothing (decision 0144: GitHub's answer only corrects a
    record). Called by the Stop gate alone; a session start and the status line never ask.
    """
    path = store.tier_b(ctx, ASKED_FILE)
    asked = _asked_at(path)
    if 0 <= time.time() - asked.get(_HUNG, 0.0) < _HUNG_SECONDS:
        return ""
    live = _to_ask(ctx)
    if not live:
        return ""
    record = min(live, key=lambda row: (asked.get(str(_as_number(row.get("number"))), 0.0),
                                        float(row.get("opened_at") or 0)))
    number = _as_number(record.get("number"))
    numbers = {str(_as_number(row.get("number"))) for row in live}
    kept = {key: at for key, at in asked.items() if key in numbers}
    # Noted before the call: a Stop that cannot note what it asked would ask the same one forever.
    if not _note_asked(path, {**kept, str(number): time.time()}):
        return ""
    said, head = _github_state(ctx, number)
    if said is None:
        _note_asked(path, {**kept, str(number): time.time(), _HUNG: time.time()})
    if said != "MERGED":
        return ""
    branch = str(record.get("branch") or "")
    settle(ctx, branch, MERGED, head=head)
    # Merged where no merge of this gate spent the founder's word on it: the word names it no
    # longer, and a refusal stops saying it "still names #N".
    spend(ctx, record, POOLED, number)
    return branch


def _asked_at(path: Path) -> dict[str, float]:
    """When each number was last asked about, and when `gh` last hung, as `ASKED_FILE` keeps
    them."""
    kept = store.read_json(path, default={})
    out: dict[str, float] = {}
    for key, value in (kept.items() if isinstance(kept, dict) else ()):
        try:
            out[str(key)] = float(value or 0)
        except (TypeError, ValueError):
            out[str(key)] = 0.0
    return out


def _note_asked(path: Path, asked: dict[str, float]) -> bool:
    """Write what the Stop asked and when. False where Tier B cannot be written."""
    try:
        store.write_json(path, asked)
    except OSError:
        return False
    return True


def _to_ask(ctx: GitContext) -> list[dict[str, Any]]:
    """The open numbered records the Stop may ask GitHub about: every one but that of the branch
    it stands on, which only once the remote let go of its head."""
    return [row for row in outstanding(ctx) if _as_number(row.get("number"))
            and (ctx.branch not in (str(row.get("branch") or ""), local_branch(row))
                 or _the_remote_let_go_of(ctx, row))]


def _the_remote_let_go_of(ctx: GitContext, record: dict[str, Any]) -> bool:
    """Has `origin` dropped the head this record is filed under, while it still has branches? What
    GitHub leaves when it merges a pull request and deletes its branch: #471's shape for a
    session that stays on the branch."""
    from .gitctx import _status

    code, listed = _status(["for-each-ref", "--format=%(refname)", "refs/remotes/origin/"],
                           ctx.worktree_root)
    names = set(listed.split()) - {"refs/remotes/origin/HEAD"}
    return code == 0 and bool(names) \
        and f"refs/remotes/origin/{record.get('branch')}" not in names


def _github_state(ctx: GitContext, number: int) -> tuple[str | None, str]:
    """The state GitHub gives pull request `number` (`MERGED`, `OPEN`, `CLOSED`), "" where `gh` is
    missing, fails or says nothing readable, None where it did not answer in time; and its head,
    which a merge settled here once the branch is gone keeps (#522)."""
    said, hung = _gh_json(ctx, ["pr", "view", str(number), "--json", "state,headRefOid"])
    if hung:
        return None, ""
    if not isinstance(said, dict):
        return "", ""
    return str(said.get("state") or ""), str(said.get("headRefOid") or "")


def fill_merged_heads(ctx: GitContext) -> int | None:
    """The head GitHub merged, kept on each merged record settled without one, and in
    `MERGED_HEADS_FILE` for each merged pull request no record here has. How many records got
    one. None where GitHub could not be asked, to be asked at a later start.

    Card 0190 kept a head from 2.30.2 on, and read the branch's ref for a record without one:
    on fuddy none of 386 merged records had one, and release/1.4.0, squashed as #963, was gone
    with its remote branch, so build/1.4.0 inside it stayed under NOBODY IS COMING BACK (#522).
    One `gh pr list`; nothing asked in a clone with no merged record or no remote.
    """
    from .gitctx import _run

    merged = [row for row in _records(ctx).values() if row.get("state") == MERGED]
    if not merged or not _run(["remote"], ctx.worktree_root, check=False).split():
        return 0
    heads = _merged_heads_on_github(ctx)
    if heads is None:
        return None
    filled = 0
    for row in merged:
        head = heads.pop(_as_number(row.get("number")), "")
        if head and not _merged_head(row):
            _write(ctx, {**row, MERGED_HEAD: head})
            filled += 1
    keep_merged_heads(ctx, list(heads.values()))
    return filled


def _merged_heads_on_github(ctx: GitContext) -> dict[int, str] | None:
    """{number: head} of the last thousand pull requests GitHub merged; None where it could not
    be asked."""
    listed = _gh_rows(ctx, ["pr", "list", "--state", "merged", "--limit", "1000",
                            "--json", "number,headRefOid"])
    if listed is None:
        return None
    heads = {_as_number(row.get("number")): str(row.get("headRefOid") or "") for row in listed}
    return {number: head for number, head in heads.items() if number and _SHA.fullmatch(head)}


def _gh_json(ctx: GitContext, args: list[str], empty: str = "null") -> tuple[Any, bool]:
    """What `gh <args>` printed, read as JSON (`empty` where it printed nothing), and whether it
    ran out of time: (None, False) where there is no `gh`, it failed or printed no JSON. With a
    deadline: a `gh` that hung once held `claude-bp status` for a minute."""
    import json
    import shutil

    gh = shutil.which("gh")
    if not gh:
        return None, False
    try:
        proc = subprocess.run([gh, *args], cwd=str(ctx.worktree_root), stdin=subprocess.DEVNULL,
                              capture_output=True, encoding="utf-8", errors="surrogateescape",
                              timeout=_GH_LOOK_SECONDS, check=False)
        return (json.loads(proc.stdout or empty) if proc.returncode == 0 else None), False
    except subprocess.TimeoutExpired:
        return None, True
    except (OSError, subprocess.SubprocessError, ValueError):
        return None, False


def _gh_rows(ctx: GitContext, args: list[str]) -> list[dict[str, Any]] | None:
    """The rows a `gh … --json` list printed; None when it could not be asked."""
    listed, _ = _gh_json(ctx, args, empty="[]")
    if not isinstance(listed, list):
        return None
    return [row for row in listed if isinstance(row, dict)]


def open_on_github(ctx: GitContext) -> list[dict[str, Any]] | None:
    """Every pull request GitHub has open in this repository, as `gh pr list --json` writes them.
    None when it could not be asked."""
    return _gh_rows(ctx, ["pr", "list", "--state", "open", "--limit", "1000",
                          "--json", "number,headRefName,baseRefName"])


def reopen_what_github_has_open(ctx: GitContext) -> int | None:
    """Every record kept as merged whose number GitHub lists as open, open again under the head
    GitHub has it on, its session kept; filed under another branch, that branch gets back the
    record it had before. How many: 0 also for a clone with no remote, which has nothing on GitHub.
    None when nothing was asked, to be asked at a later start: no record kept as merged with a
    number yet, or GitHub could not be asked.

    What card 0124's defect left: #477, opened in a subshell, was filed under the branch the
    session stood on, which the trunk already held, and settled as merged there while GitHub had
    it open on fix/founder-defaults-delegation. The rows written under the wrong branch for that
    number go, so what that branch had before (#463, merged) is its latest again. One question
    to GitHub: what it has open.
    """
    from .gitctx import _run

    if not _run(["remote"], ctx.worktree_root, check=False).split():
        return 0
    merged = {_as_number(row.get("number")): row for row in _records(ctx).values()
              if row.get("state") == MERGED and _as_number(row.get("number"))}
    if not merged:
        return None
    listed = open_on_github(ctx)
    if listed is None:
        return None
    heads = {_as_number(row.get("number")): str(row.get("headRefName") or "") for row in listed}
    wrong = {number: (row, heads[number]) for number, row in merged.items() if heads.get(number)}
    _drop_misfiled(ctx, wrong)
    _reopen(ctx, wrong)
    return len(wrong)


def _drop_misfiled(ctx: GitContext, wrong: dict[int, tuple[dict[str, Any], str]]) -> None:
    """Under the wrong branch, every row of each pull request filed there: those carrying its
    number, and the opening row `pre-tool` wrote before the number was known, which shares its
    `opened_at`. Left, that row (number 0, open) was the branch's latest, and the trunk settled it
    again."""
    misfiled = {(str(row["branch"]), key) for number, (row, head) in wrong.items()
                if head != row["branch"]
                for key in (f"#{number}", f"@{float(row.get('opened_at') or 0):.6f}")}
    if not misfiled:
        return

    def of_it(row: Any) -> bool:
        if not isinstance(row, dict):
            return False
        branch = str(row.get("branch") or "")
        return (branch, f"#{_as_number(row.get('number'))}") in misfiled \
            or (branch, f"@{float(row.get('opened_at') or 0):.6f}") in misfiled
    store.compact_jsonl(store.tier_b(ctx, PR_FILE),
                        lambda rows: [row for row in rows if not of_it(row)])


def _reopen(ctx: GitContext, wrong: dict[int, tuple[dict[str, Any], str]]) -> None:
    """Each pull request of `wrong` open again under the head GitHub has it on, its session and
    what the founder's word stamped on it kept; not where it is open there already."""
    records = _records(ctx)
    for number, (row, head) in wrong.items():
        there = records.get(head) or {}
        if there.get("state") == OPEN and _as_number(there.get("number")) == number:
            continue
        reopened = {key: value for key, value in row.items()
                    if key not in ("settled_at", SETTLED_BY, LOCAL)}
        if row.get(LOCAL) and head == row["branch"]:
            reopened[LOCAL] = row[LOCAL]
        _write(ctx, {**reopened, "branch": head, "state": OPEN})


def _merged_by_number(ctx: GitContext, records: list[dict[str, Any]]) -> set[int]:
    """The numbers of `records` GitHub has written into their trunk's history as merged.

    A squash leaves no ancestor and its branch often stays, so the other tests settled none of
    them: sixteen of one clone's eighteen numbered records said OPEN over pull requests merged
    up to ten days before, and every board offered them as ready to merge. One `git log` per
    base, of the subjects since the oldest of them was opened.
    """
    found: set[int] = set()
    for base, since in _oldest_by_base(records).items():
        found |= _numbers_in_history(ctx, f"origin/{base}", since)
    return found


def _oldest_by_base(records: list[dict[str, Any]]) -> dict[str, float]:
    """When the oldest record with a number was opened, against each base."""
    oldest: dict[str, float] = {}
    for record in records:
        if _as_number(record.get("number")) > 0:
            base = str(record.get("base") or "") or "main"
            opened = float(record.get("opened_at") or 0)
            oldest[base] = min(oldest.get(base, opened), opened)
    return oldest


def _numbers_in_history(ctx: GitContext, ref: str, since: float) -> set[int]:
    """The pull request numbers the subjects of `ref` name as merged since `since`, give or
    take a day of clocks. Empty where git cannot answer."""
    from .gitctx import _status

    code, log = _status(["log", f"--since={max(int(since) - 86_400, 0)}", "--format=%s", ref, "--"],
                        ctx.worktree_root)
    if code != 0:
        return set()
    numbers: set[int] = set()
    for subject in log.splitlines():
        match = _SQUASHED.search(subject) or _MERGE_COMMIT.match(subject)
        if match:
            numbers.add(int(match.group(1)))
    return numbers


def closes(ctx: GitContext, tool_name: str, command: str, tool_input: dict[str, Any],
           cwd: str = "") -> str:
    """The branch whose open pull request this call closes without merging, or "".

    `gh pr close` names what it closes by number, by URL, by branch, or not at all — which
    is the current branch, the same way `gh pr merge` reads it. A number only resolves
    through a record that learned it; one that did not is left to `reconcile`, which finds it
    once the branch is deleted. A call naming another repository closes nothing here: its
    numbers and branch names are that repository's.
    """
    branch = _closed_branch(ctx, tool_name, command, tool_input, cwd)
    if branch and about_this_repository(ctx, tool_name, tool_input, command):
        return branch
    return ""


def _closed_branch(ctx: GitContext, tool_name: str, command: str, tool_input: dict[str, Any],
                   cwd: str) -> str:
    """What `closes` reads out of the call, before asking whose repository it is about."""
    if _CLOSES_TOOL.search(tool_name):
        if str(tool_input.get("state") or "").lower() != "closed":
            return ""
        return _numbered(ctx, _as_number(tool_input.get("pullNumber")))
    found = _gh_subcommand(command, "close", _CLOSES_SHELL)
    if found is None:
        return ""
    return _branch_named(ctx, found, command, cwd, "close")


def readiness(ctx: GitContext, tool_name: str, command: str, tool_input: dict[str, Any],
              cwd: str = "") -> tuple[str, bool] | None:
    """The branch whose open pull request this call marks ready or turns back into a draft,
    and whether it is a draft after it. None when the call does neither.

    `gh pr ready` names its pull request the way `gh pr close` does, and `--undo` is the
    way back. The structured tool says it with `draft` on `update_pull_request`. Read so a
    draft that is marked ready becomes an ordinary obligation again, with the one demand it
    is owed, instead of staying paused on the board after the work went on (#239).
    """
    if _CLOSES_TOOL.search(tool_name):
        draft = tool_input.get("draft")
        if not isinstance(draft, bool):
            return None
        branch = _numbered(ctx, _as_number(tool_input.get("pullNumber")))
    else:
        found = _gh_subcommand(command, "ready", _READIES_SHELL)
        if found is None:
            return None
        draft = "--undo" in (found[3:] if isinstance(found, list) else command.split())
        branch = _branch_named(ctx, found, command, cwd, "ready")
    if not branch or not about_this_repository(ctx, tool_name, tool_input, command):
        return None
    return branch, draft


def redraft(ctx: GitContext, branch: str, draft: bool) -> None:
    """Record that this branch's open pull request is now a draft, or now ready for review."""
    record = _record_of(ctx, branch)
    if record and record.get("state") == OPEN and bool(record.get("draft")) != draft:
        _write(ctx, {**record, "draft": draft})


def _branch_named(ctx: GitContext, found, command: str, cwd: str, verb: str) -> str:
    """The branch of the pull request a `gh pr close` or `gh pr ready` names.

    By number or URL through the record that learned it, by branch as written, or by
    naming none, which is the branch checked out where the command runs.
    """
    selector = _selector(found)
    if not selector:
        return (_branch_where(command, verb, cwd)
                or ("" if _elsewhere_on_the_line(command, verb, cwd) else ctx.branch))
    number = int(selector) if selector.isdigit() else number_in(selector)
    return _numbered(ctx, number) if number else selector


def _selector(found) -> str:
    """What `gh pr close` or `gh pr ready` was pointed at: a number, a URL, a branch, or ""."""
    if not isinstance(found, list):
        return found.group("number") or ""
    tokens = iter(found[3:])
    for token in tokens:
        if token in _FLAGS_WITH_VALUES:
            next(tokens, None)
        elif not token.startswith("-"):
            return token
    return ""


def _as_number(raw: Any) -> int:
    try:
        return int(raw or 0)
    except (TypeError, ValueError):
        return 0


def _numbered(ctx: GitContext, number: int) -> str:
    """The branch of the open obligation carrying this pull request number, or ""."""
    if number <= 0:
        return ""
    for name, record in _records(ctx).items():
        if record.get("state") == OPEN and _as_number(record.get("number")) == number:
            return name
    return ""


def outstanding(ctx: GitContext) -> list[dict[str, Any]]:
    """Every pull request this clone knows about and has not seen the end of."""
    now = time.time()
    live = [
        row for row in _records(ctx).values()
        if row.get("state") == OPEN and now - float(row.get("opened_at") or 0) < MAX_AGE_SECONDS
    ]
    live.sort(key=lambda r: float(r.get("opened_at") or 0), reverse=True)
    return live


def superseded(ctx: GitContext, rows: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """{branch: the record superseding it} for each open pull request in `rows` (`outstanding` where
    none are given) whose head an open, non-draft pull request into the same base carries.

    A session folded #58, #63 and #73 into #77 and every board went on calling all four ready to
    merge (#501). Carried is git ancestry, each head read as `_tip` reads it: no content compared,
    so a squash or a cherry-pick is not read. "The same base" is `into`, `base` where a record
    has none: a stack's lower pull request is what the one above is opened onto, and lands first
    (decision 0109). A draft is paused work (decision 0024): it is shown superseded, it supersedes
    nothing. The one named is itself not superseded (a chain names its top), and of two at one
    commit the newer carries the older. A head this clone has no ref for makes no claim either way.

    Read every minute by the founder's glance: no git at all unless two records share a base, then
    one `for-each-ref` for every head, one `merge-base --independent` per base, and
    `--is-ancestor` only for a head under two tops or more, or a draft's. {} where git cannot say.
    """
    groups = _sharing_a_base(outstanding(ctx) if rows is None else rows)
    if not groups:
        return {}
    found: dict[str, dict[str, Any]] = {}
    try:
        tips = _tips(ctx, [row for group in groups for row in group])
        for group in groups:
            found.update(_superseded_in(ctx, group, tips))
    except (OSError, subprocess.SubprocessError):
        return {}
    return found


def _sharing_a_base(rows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """`rows` by the base each goes into (`into`, `base` where a record has none), only the bases
    two or more go into, one of them no draft."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(str(row.get("into") or row.get("base") or ""), []).append(row)
    return [group for group in groups.values()
            if len(group) > 1 and not all(row.get("draft") for row in group)]


def _tips(ctx: GitContext, rows: list[dict[str, Any]]) -> dict[str, str]:
    """{branch: its head} for `rows`, as `_tip` reads one (the remote's copy first, then this
    clone's branch), in one git call. A branch git has no ref for is left out."""
    from .gitctx import _run

    wanted = {str(row.get("branch") or ""): (f"refs/remotes/origin/{row.get('branch')}",
                                             f"refs/heads/{local_branch(row)}")
              for row in rows if row.get("branch")}
    refs: dict[str, str] = {}
    listed = _run(["for-each-ref", "--format=%(objectname) %(refname)",
                   *sorted({ref for pair in wanted.values() for ref in pair})],
                  ctx.worktree_root, check=False)
    for entry in listed.splitlines():
        sha, _, ref = entry.partition(" ")
        refs[ref] = sha
    heads = {branch: refs.get(remote) or refs.get(local) for branch, (remote, local) in wanted.items()}
    return {branch: head for branch, head in heads.items() if head}


def _superseded_in(ctx: GitContext, group: list[dict[str, Any]],
                   tips: dict[str, str]) -> dict[str, dict[str, Any]]:
    """`superseded` for one base's records."""
    known = sorted((row for row in group if tips.get(str(row.get("branch") or ""))),
                   key=lambda row: float(row.get("opened_at") or 0), reverse=True)
    # Each commit an open non-draft pull request stands at, owned by the newest one there.
    owner: dict[str, dict[str, Any]] = {}
    for row in known:
        if not row.get("draft"):
            owner.setdefault(tips[str(row["branch"])], row)
    tops = _tops(ctx, list(owner)) if len(known) > 1 else []
    found: dict[str, dict[str, Any]] = {}
    for row in known:
        top = _carrying(ctx, row, tips[str(row["branch"])], tops)
        if top and owner[top] is not row:
            found[str(row["branch"])] = owner[top]
    return found


def _tops(ctx: GitContext, heads: list[str]) -> list[str]:
    """Those of `heads` no other contains, in the order given: one git call, none for one head."""
    from .gitctx import _run

    if len(heads) < 2:
        return heads
    independent = set(_run(["merge-base", "--independent", *heads], ctx.worktree_root,
                           check=False).split())
    return [head for head in heads if head in independent]


def _carrying(ctx: GitContext, row: dict[str, Any], tip: str, tops: list[str]) -> str:
    """The first of `tops` that contains `tip`, "" where none does. A non-draft's head is one
    of the heads `tops` were read from, so with one top no git call is needed for it."""
    from .gitctx import is_ancestor

    if tip in tops or not tops:
        return tip if tip in tops else ""
    if len(tops) == 1 and not row.get("draft"):
        return tops[0]
    return next((top for top in tops if is_ancestor(ctx, tip, top)), "")


def superseded_state(row: dict[str, Any], by: dict[str, Any]) -> str:
    """What a superseded pull request's row says in place of "ready to merge": which one carries
    it, and the command that closes it (the plugin closes nothing itself)."""
    def named(record: dict[str, Any]) -> str:
        return f"#{record['number']}" if record.get("number") else str(record.get("branch") or "?")

    closing = row.get("number") or row.get("branch") or ""
    return f"superseded by {named(by)}, close it: gh pr close {closing}"


def branches_without_one(ctx: GitContext, hours: float) -> list[tuple[str, float]]:
    """Branches carrying unmerged commits that no pull request here has ever been about.

    (branch, age in hours of its last commit), oldest first. The live example from the
    reporting repository: `chore/untrack-ledger-plan-files`, one commit, no pull request
    ever opened, a hundred and twenty-six commits behind the trunk by the time anybody
    noticed — and it was fixing the very problem that three later issues were about.
    Nothing showed it: not the board, not `gh pr list`, only `git branch` (#220).

    ONE git call, whatever the branch count. `--no-merged` is what makes that possible, and
    at a hundred and thirty-five local branches the alternative — asking git about each one
    — is a hundred and thirty-five processes on every session start.

    What it cannot know is a pull request opened on the website: nothing here calls the
    network, and an open record older than `MAX_AGE_SECONDS` has left the log. So the line that
    reports this says "no pull request recorded here" and names the command that asks GitHub,
    rather than asserting there is none: fuddy's feat/mm-session-host, open as draft #1097, read
    as one "this clone has seen" none of (#526).

    A branch a live session is standing on is never named, whatever its age. This line is
    about work nobody is coming back to, and somebody is on that one right now.
    """
    if hours <= 0:
        return []
    from . import sessions
    from .gitctx import trunk

    found = trunk(ctx)
    if not found.remote:
        return []
    known = _names_that_hide(ctx)
    try:
        known.update(record.branch for record in sessions.live_sessions(ctx) if record.branch)
    except Exception:  # noqa: BLE001 - a naming line must never fail a session start
        return []
    now = time.time()
    out = [
        (branch, (now - committed) / 3600.0)
        for branch, committed in _unmerged_branches(ctx, found.remote)
        if branch not in known and branch != found.name
        and (now - committed) / 3600.0 >= hours
    ]
    inside = _inside_a_pull_request(ctx, [branch for branch, _age in out])
    return sorted([row for row in out if row[0] not in inside], key=lambda row: row[1], reverse=True)


def _names_that_hide(ctx: GitContext) -> set[str]:
    """The branch names a record here keeps off the NOBODY IS COMING BACK line by name alone.

    Not a merged one's that kept its head: that hides its branch only while the tip is inside the
    head, which `_inside_a_pull_request` asks. By name, fix/ozon-link-card stayed off the line
    with 12 commits made after #1044 merged under it (#526). One merged with no head kept, or a
    head git does not have, still hides by name: there is nothing to ask. GitHub's head is often
    one never fetched here ("Update branch", then a squash), and the branch was listed though the
    trunk had taken its pull request in. One git call, none where no merged record kept a head."""
    records = _records(ctx)
    present = _heads_git_has(ctx, {_merged_head(row) for row in records.values()
                                   if row.get("state") == MERGED} - {""}) or set()
    return {name for branch, row in records.items()
            if not (row.get("state") == MERGED and _merged_head(row) in present)
            for name in (branch, str(row.get(LOCAL) or "")) if name}


def _heads_git_has(ctx: GitContext, heads: set[str]) -> set[str] | None:
    """Those of `heads` git has; None where git cannot say. No call for no heads."""
    from .gitctx import _run

    if not heads:
        return set()
    try:
        # A head git does not have, its branch deleted and collected or never fetched, refuses
        # the whole `for-each-ref` it would be handed to: only the ones git has are asked about.
        return set(_run(["rev-list", "--no-walk", "--ignore-missing", *sorted(heads)],
                        ctx.worktree_root, check=False).split())
    except (OSError, subprocess.SubprocessError):
        return None


def _inside_a_pull_request(ctx: GitContext, branches: list[str]) -> set[str]:
    """Those of `branches` whose tip is in the head of a pull request recorded here as merged:
    work that arrived, never work nobody is coming back to.

    Agents' branches merged locally into one branch whose pull request was squash-merged stay
    `--no-merged` to the trunk for good, and the start named them as abandoned, advising a pull
    request for each (#514). A merged record's head is the one kept at its settling
    (`MERGED_HEAD`); a record with none hides nothing. Its branch's ref is not the head the merge
    took in: one that moved after the merge hid a branch cut from commits no pull request ever
    held (#523). Not an open one's: a branch standing on an open pull request's commits has
    arrived nowhere yet, and the line still names it; nor one closed unmerged, which carried
    nothing in.
    Two git calls at most, none where no branch is asked about or no record has a head.
    """
    from .gitctx import _run

    if not branches:
        return set()
    rows = [row for row in _records(ctx).values() if row.get("state") == MERGED]
    heads = {_merged_head(row) for row in rows if _merged_head(row)} | set(_kept_merged_heads(ctx))
    if not heads:
        return set()
    present = _heads_git_has(ctx, heads)
    if not present:
        return set()
    try:
        listed = _run(["for-each-ref", "--format=%(refname:short)",
                       *(f"--merged={head}" for head in present), "refs/heads/"],
                      ctx.worktree_root, check=False)
    except (OSError, subprocess.SubprocessError):
        return set()
    return set(listed.splitlines()) & set(branches)


def _unmerged_branches(ctx: GitContext, trunk: str) -> list[tuple[str, float]]:
    """Local branches not merged into `trunk`, with the unix time of their last commit."""
    from .gitctx import _run

    try:
        raw = _run(
            ["for-each-ref", f"--no-merged={trunk}",
             "--format=%(refname:short)%09%(committerdate:unix)", "refs/heads/"],
            ctx.worktree_root, check=False,
        )
    except Exception:  # noqa: BLE001 - a naming line must never fail a session start
        return []
    rows: list[tuple[str, float]] = []
    for line in raw.splitlines():
        name, _, when = line.partition("\t")
        if name.strip() and when.strip().isdigit():
            rows.append((name.strip(), float(when.strip())))
    return rows


def idle(ctx: GitContext, days: float) -> list[tuple[int, str, float]]:
    """Open pull requests nothing has moved: (number, branch, age in days), oldest first.

    Three of them sat for a month on the reporting repository — 21.08, 29.08, 31.08 — and
    the only surface that knew was GitHub's own list, which nobody was reading. Read from
    the obligations this clone already records, so it costs no network call and no process.
    """
    if days <= 0:
        return []
    now = time.time()
    out = [
        (int(row.get("number") or 0), str(row.get("branch") or ""),
         (now - float(row.get("opened_at") or now)) / 86400.0)
        for row in outstanding(ctx)
    ]
    return sorted([row for row in out if row[2] >= days], key=lambda row: row[2], reverse=True)


def unhanded(ctx: GitContext, branch: str) -> dict[str, Any] | None:
    """This branch's open pull request, if it is ready and the founder has not been told.

    Not a draft. A draft is how work is paused, and the demand this feeds says "merge it" or
    "show it to the founder for their `+merge`" — both of them a push toward a merge the
    founder asked to hold (#239). Left unhanded rather than handed off, so the demand is
    still there, once, when the draft is marked ready.
    """
    record = _record_of(ctx, branch)
    if not record or record.get("state") != OPEN or record.get("draft"):
        return None
    return None if record.get("handed_off_at") else record


def handed_off(ctx: GitContext, branch: str) -> bool:
    """Has this branch's pull request already been put to the founder?

    `stop_demand` tells the session to report exactly what is in the way and stop, and not
    to push changes to make the check pass on the founder's items. Once that has been said, a session standing
    still on an unchanged tree is a session doing as it was told — which is why the evidence
    gate reads this before refusing the same thing a third and fourth time (#206).
    """
    record = _record_of(ctx, branch) or {}
    return bool(record.get("handed_off_at"))


def hand_off(ctx: GitContext, record: dict[str, Any], blockers: list[str],
             session_id: str = "") -> None:
    """Mark the obligation as surfaced, so it is raised once and then carried.

    Called BEFORE the block that raises it, not after. A session that ignores the block,
    crashes, or hits the escalation ceiling must not meet the same block on its next Stop
    — one unignorable interruption per pull request is the whole budget, and past that the
    board is what keeps it from being forgotten.

    `ctx` is the branch's own tree, where the Stop gate read `blockers`, and `session_id` the
    session they were shown to; see `_shown`.

    Written over the record as it stands now, never over the one the caller read. The Stop
    gate reads the record, then reads the founder's word back from the transcript, which
    writes what that word accepted onto the record, and then hands off: with the first copy
    written back, the acceptance was gone, and the merge the hand-off asked for was refused
    over the finish the founder had just accepted.
    """
    latest = _records(ctx).get(str(record.get("branch") or "")) or record
    _write(ctx, {**latest, "handed_off_at": time.time(), "blockers": blockers[:8],
                 **_shown(blockers, session_id)})


def refresh_blockers(ctx: GitContext, branch: str, problems: list[str] | None = None) -> bool:
    """Write what stands in the way of a handed-off pull request now, `problems` where the caller
    has just judged them. Whether the record changed.

    The founder's status line and `claude-bp status` call a pull request blocked by what its
    hand-off listed, and a pull request is handed off once: one listed with a stray file, or a
    run their own message stopped, read as blocked to its merge, whatever had cleared since and
    whatever a release changed about it (#309). Neither a draft nor one never handed off: the
    hand-off writes those itself.
    """
    record = _record_of(ctx, branch)
    if (not record or record.get("state") != OPEN or record.get("draft")
            or not record.get("handed_off_at")):
        return False
    now = list(problems if problems is not None
               else blockers(ctx, str(record.get("base") or "main"), branch))[:8]
    if now == list(record.get("blockers") or []):
        return False
    _write(ctx, {**record, "blockers": now})
    post_hand_off(ctx, branch, now, str(record.get("session_id") or ""))
    return True


def tell_the_newly_listed(ctx: GitContext, branch: str, session_id: str) -> str:
    """What a Stop says to `session_id` of the review findings that reached a handed-off pull
    request's list since it was put to the founder: "" for none. Each is marked told, with the
    moment, before it is said, so it is said once (decision 0014).

    The hand-off is said once per pull request, and a Stop after it only rewrote the record's
    `blockers`. A reviewer came back blocking on the fixed diff, the session described its
    findings to the founder, they said `+merge`, and the merge was refused over that verdict
    because nothing had listed it to them, and asked for the word again (#508). Judged against
    what was shown, told and accepted, never against `blockers`: `pr-opened` writes a verdict
    it hears there before the Stop. Not in `refresh_blockers`, which a session start calls too.
    """
    record = _record_of(ctx, branch) or {}
    if not _handed_off_and_open(record):
        return ""
    listed = findings_in([str(text) for text in record.get("blockers") or []])
    new = _not_yet_put(record, listed)
    if not new:
        return ""
    now = time.time()
    kept = {text: at for text, at in _told(record).items() if text in listed}
    _write(ctx, {**record, SHOWN_TO: session_id,
                 TOLD_FINDINGS: {**kept, **{text: now for text in new}}})
    return _newly_listed(f"#{record['number']}" if record.get("number") else f"on {branch}", new)


def _handed_off_and_open(record: dict[str, Any]) -> bool:
    """An open pull request, not a draft, that was put to the founder."""
    return bool(record.get("state") == OPEN and not record.get("draft")
                and record.get("handed_off_at"))


def _not_yet_put(record: dict[str, Any], listed: list[str]) -> list[str]:
    """The findings of `listed` no hand-off, refusal or Stop put to the founder, nor their word
    took off."""
    known = {*_told(record), *(str(text) for text in record.get(SHOWN_FINDINGS) or []),
             *(str(text) for text in record.get(FINDINGS_ACCEPTED) or [])}
    return [text for text in listed if text not in known]


def _newly_listed(named: str, new: list[str]) -> str:
    """What a Stop says of the findings `new` that reached pull request `named`'s list after its
    hand-off, in the hand-off's own words for what to do with them."""
    items = "\n".join(f"  - {text}" for text in new)
    return (
        f"claude-bestpractice: pull request {named} was put to the founder, and since then "
        f"{len(new)} more thing(s) reached its merge's list:\n{items}\n"
        f"{_what_to_do_with(new)}\n"
        "This will not be raised again; it is now on the board until the pull request is "
        f"merged or closed.{_how_findings_are_decided(new)}"
    )


def _told(record: dict[str, Any]) -> dict[str, Any]:
    """The findings a Stop told after the hand-off (`TOLD_FINDINGS`), each with when; {} for none."""
    told = record.get(TOLD_FINDINGS)
    return {str(text): at for text, at in told.items()} if isinstance(told, dict) else {}


def blockers(ctx: GitContext, base: str, head: str = "", session_id: str = "") -> list[str]:
    """Everything standing between this branch and a merge, in plain language: what the merge
    gate holds of its own head and diff (`mergecheck.judge`) and the `independent-reviewer`'s
    blocking verdict, without what the founder's word after seeing it took off.

    The same list for the Stop gate's hand-off, the founder's status line and the merge, so a
    pull request shown as ready is the one that merges. Nothing else: a red record of another
    tree, an UNVERIFIED finish, a review finding of the commit reviewer and a migration number
    were listed too, and in thirty days stood in front of 50 merges, 3 of them rightly
    (decision 0144). The suite passing on the commit the merge takes is what decides green.

    `session_id` is the chat asking: its `+migration` takes a migration that loses data off the
    list, as the merge gate's does (decision 0201). Asked for no chat, the item stays.
    """
    from . import mergecheck

    # As this clone names it, the local branch, where GitHub has it on another head (#325).
    branch = head or ctx.branch
    # A record whose head IS its base is misfiled, not strict — the branch can never gain
    # commits over itself, so the gate would refuse forever (#79).
    if branch == base:
        return []
    record = _record_of(ctx, branch) or {"branch": branch, "base": base}
    problems = mergecheck.judge(ctx, record, base, branch, session_id).problems
    problems += mergecheck.blocking_review(ctx, record, branch)
    return _not_merged_past(ctx, branch, problems)



# When a merge of this pull request was last refused over its blockers, which that refusal
# told the session to take to the founder.
REFUSED = "refused_at"

# The session a refusal or a hand-off was last put to: the chat the founder's next word is said in.
SHOWN_TO = "shown_to"

# The review findings a refusal or a hand-off last listed, as it listed them, and those the
# founder's `+merge` after it took off this pull request's list.
SHOWN_FINDINGS = "findings_shown"
FINDINGS_ACCEPTED = "findings_accepted"
# The review findings that reached a handed-off pull request's list after its hand-off, each with
# the moment a Stop said it to the session (`tell_the_newly_listed`): the founder's `+merge` at or
# after that moment takes it off, as one after a hand-off or a refusal takes off what they listed.
TOLD_FINDINGS = "findings_told"
# How `mergecheck` lists a change to the files that decide what a green run is. Decided by the
# founder as a review finding is: their `+merge` after seeing it takes it off (decision 0120).
DECIDES_GREEN = "changes what decides green: "
# How `mergecheck.blocking_review` lists the `independent-reviewer`'s blocking verdict on the
# diff as it stands, decided by the founder as a review finding is (#426).
REVIEW_BLOCKING = "the independent review found "
# Either of those, as a merge's blockers list it.
_FINDING = re.compile(rf"^(?:{re.escape(DECIDES_GREEN)}"
                      rf"|{re.escape(REVIEW_BLOCKING)})")


def _accept_its_findings(ctx: GitContext, branch: str, said: float) -> None:
    """Record the founder's word, said at `said`, as their decision on the review findings a
    refusal or a hand-off listed to them before it.

    A finding is a rule's claim about the code, and whether a pull request merges with it
    standing is the founder's to say. The refusal promised
    the merge "as soon as the list above is empty", and nothing but rewriting the code to dodge
    the rule emptied it: a guard on a new test was flagged, the founder said `+merge` after
    reading it, and the merge was refused again with the same list (#283). Kept for the pull
    request, not its commit: a finding is about a file, and merging the base into the branch
    leaves it where the founder saw it. One the list did not carry is put to them in its turn.
    """
    from . import delivery

    record = _record_of(ctx, branch) or {}
    seen_at = max(delivery.stamp(record.get("handed_off_at")), delivery.stamp(record.get(REFUSED)))
    shown = ([str(text) for text in record.get(SHOWN_FINDINGS) or []]
             if 0 < seen_at <= said else [])
    shown += [text for text, at in _told(record).items() if 0 < delivery.stamp(at) <= said]
    if shown:
        accepted = sorted({*(str(text) for text in record.get(FINDINGS_ACCEPTED) or []), *shown})
        _write(ctx, {**record, FINDINGS_ACCEPTED: accepted})


def note_refusal(ctx: GitContext, branch: str, head: str = "", problems: list[str] | None = None,
                 session_id: str = "") -> None:
    """Record that this branch's blockers, `problems`, were just put to the founder by a refused
    merge, in the chat `session_id` is. `head` is what `pre-tool` passes, and nothing reads it
    since an UNVERIFIED finish is no longer listed (decision 0144)."""
    del head
    record = _record_of(ctx, branch)
    if record and record.get("state") == OPEN:
        _write(ctx, {**record, REFUSED: time.time(), **_shown(problems or [], session_id)})


def _shown(problems: list[str], session_id: str) -> dict[str, Any]:
    """What a refusal or a hand-off put to the founder: the findings it listed, which their next
    word takes off, and the session it reached."""
    return {SHOWN_TO: session_id, SHOWN_FINDINGS: findings_in(problems)}


def findings_in(problems: list[str]) -> list[str]:
    """The review findings among a merge's blockers, which the founder's word can take off it."""
    return [problem for problem in problems if _FINDING.match(problem)]


def awaits_the_founder(problems: list[str]) -> bool:
    """Whether a merge's list carries an item only the founder's word takes off: a change to what
    decides green, the reviewer's blocking verdict, code changed since their `+merge`, or a
    migration that loses data. Their word may be in the transcript and nowhere else."""
    from . import mergecheck

    return any(not mergecheck.the_sessions(problem) for problem in problems)


def _not_merged_past(ctx: GitContext, branch: str, findings: list[str]) -> list[str]:
    """`findings` without those the founder merged past, having been shown them
    (`_accept_its_findings`)."""
    accepted = set((_record_of(ctx, branch) or {}).get(FINDINGS_ACCEPTED) or [])
    return [text for text in findings if text not in accepted]


def _files_against(ctx: GitContext, base: str, head: str = "HEAD") -> set[str] | None:
    """Paths this branch changes relative to its merge base with `base`.

    None when git cannot answer — an unknown base, an unborn branch — and the caller then
    keeps every finding. Losing a real finding is worse than repeating a stale one, so the
    filter only ever narrows on an answer it actually got.

    `origin/<base>` first, and the local branch only where there is no remote one. A pull
    request is measured against the remote base, and a local trunk is wherever somebody last
    fast-forwarded it: in a fresh clone it sat 19 commits behind, so a 20-file branch was
    measured as 81. Wider was safe while every caller filtered review findings with this; it
    is not since `settle_delivered` closes cards with it, where a merge of one file closed a
    card over somebody else's already-merged release (card 0061). The first ref git can
    answer for is the answer, empty included — falling through on an empty diff is how the
    stale ref got asked.
    """
    from .gitctx import _status

    for ref in (f"origin/{base}", base):
        code, listed = _status(["diff", "--name-only", f"{ref}...{head or 'HEAD'}"], ctx.worktree_root)
        if code == 0:
            return {line.strip() for line in listed.splitlines() if line.strip()}
    return None


# How many other open pull requests a branch is measured against: two git calls each, asked by
# `claude-bp status` per row and by the Stop that hands one off.
COLLISION_ROWS = 8


def collisions(ctx: GitContext, branch: str) -> list[str]:
    """Each other open pull request of this clone that changes a file `branch`'s does and that git
    cannot merge beside it, one line apiece naming it and the files. [] where git cannot say.

    Two trees writing one file is allowed, since a lease holds in its own tree (#163). An
    end-to-end checkup's two sessions did, and both pull requests were then shown as ready to
    merge, though whichever merged second would conflict. Asked of git alone: the files both
    change, then `git merge-tree` on the two heads, so lines that merge cleanly are not named.
    """
    mine = _record_of(ctx, branch) or {"branch": branch}
    here = local_branch(mine)
    base = str(mine.get("base") or "main")
    ours = _files_against(ctx, base, here) or set()
    found = (_collision(ctx, here, ours, row, base) for row in outstanding(ctx)[:COLLISION_ROWS])
    return [line for line in found if line]


def _collision(ctx: GitContext, here: str, ours: set[str], row: dict[str, Any], base: str) -> str:
    """`row`'s line for `collisions`, or "" where it changes none of `ours` or git merges it."""
    from .gitctx import _status

    there = local_branch(row)
    theirs = _files_against(ctx, str(row.get("base") or base), there) if there != here else None
    both = sorted(ours & (theirs or set()))
    if not both:
        return ""
    code, _ = _status(["merge-tree", "--write-tree", "--name-only", "--no-messages", here, there],
                      ctx.worktree_root)
    if code != 1:
        # 0 merges cleanly; any other is git unable to say (no `--write-tree` before 2.38),
        # which names nobody, as the docstring of `collisions` says.
        return ""
    named = f"#{row['number']}" if row.get("number") else there
    return (f"{named} on {there} changes {', '.join(both[:4])} too and git finds them in "
            "conflict: whichever merges second needs a rebase onto the first")


def collision_note(ctx: GitContext, branch: str) -> str:
    """`collisions` as a paragraph a hand-off ends with, or ""."""
    found = collisions(ctx, branch)
    return ("\nAnother open pull request of this clone changes the same lines:\n"
            + "\n".join(f"  - {line}" for line in found)) if found else ""


def delivered_paths(ctx: GitContext, base: str, head: str = "") -> list[str]:
    """The files a merge of `head` into `base` would carry, or [] when git cannot say.

    Public because the ledger asks it. A card names the files it is about, so the only
    mechanical answer to "did this merge finish that card" is whether the merge carried
    them — and empty is the right answer to fall back on, because it closes nothing.
    """
    found = _files_against(ctx, base, head or "HEAD")
    return sorted(found) if found else []


def still_carrying(ctx: GitContext, session_id: str, base: str,
                   delivered: str = "") -> Callable[[Any], list[str]]:
    """For a card: what else of this chat's touches a file it names and is not in the trunk.

    Its other open pull requests, by number, and its other trees holding work of their own,
    by name: uncommitted, or committed and neither merged nor squashed into the trunk. Not
    `delivered`, the branch whose merge is asking, and not a draft, which is paused work
    (decision 0024). What git cannot answer for names nothing: a card is then closed as it
    was before this was asked.
    """
    from . import plan

    at_work = _open_beside(ctx, session_id, delivered) + _trees_at_work(ctx, session_id, base,
                                                                        delivered)

    def of(card: Any) -> list[str]:
        named = [label for label, files in at_work if plan.carried_by(card, files)]
        return list(dict.fromkeys(named))

    return of


def _open_beside(ctx: GitContext, session_id: str, delivered: str) -> list[tuple[str, list[str]]]:
    """This chat's other open pull requests that are not drafts: (its number, its files)."""
    ours = _the_chats(ctx, session_id)
    found = []
    for record in outstanding(ctx):
        branch = str(record.get("branch") or "")
        if branch == delivered or record.get("draft") or not ours(record.get("session_id")):
            continue
        files = _files_against(ctx, str(record.get("base") or ""), branch)
        if files:
            found.append((_called(record, branch), sorted(files)))
    return found


def _trees_at_work(ctx: GitContext, session_id: str, base: str,
                   delivered: str) -> list[tuple[str, list[str]]]:
    """This chat's other trees with work the trunk lacks: (the tree's name, its files).
    A subagent's tree is one: its hooks run under the session's id, in the tree it works in."""
    from . import delivery, sessions
    from .gitctx import GitError, resolve

    found = []
    for identity in sorted(sessions.identities(ctx, session_id)):
        record = sessions.get(ctx, identity)
        try:
            here = resolve(record.worktree) if record else None
        except (GitError, OSError):
            here = None
        if here is None or here.branch == delivered:
            continue
        files = set(delivery.uncommitted(here))
        if base and delivery.carries_its_own(here, base):
            files |= _files_against(here, base) or set()
        if files:
            found.append((os.path.basename(record.worktree.rstrip('/')), sorted(files)))
    return found


def the_sessions_to_clear(problems: list[str]) -> bool:
    """Is every item on a merge's list one the session clears with nothing changed in the code
    and nothing asked of the founder: a run made of the commit it merges, or a review started?"""
    from . import mergecheck

    return bool(problems) and all(mergecheck.the_sessions(problem) for problem in problems)


# When a finish last said to merge a pull request whose merge was refused for want of a run.
WOKEN = "woken_for_merge_at"


def _waiting_on_a_run(ctx: GitContext, branch: str) -> dict[str, Any] | None:
    """The open record of `branch` refused at a merge, or handed off at a finish, since a finish
    last said to merge it; None for none."""
    record = _record_of(ctx, branch)
    if not record or record.get("state") != OPEN or record.get("draft"):
        return None
    refused = max(float(record.get(REFUSED) or 0), float(record.get("handed_off_at") or 0))
    return record if refused and float(record.get(WOKEN) or 0) < refused else None


def merge_waiting_on_the_run(ctx: GitContext, branch: str, session_id: str = "") -> str:
    """What a finish whose suite just passed says, once, about the pull request of `branch` whose
    merge was refused, or which was handed off, before it: "" where none waits, the founder's
    word does not cover it, or anything still stands in its way.

    The run a refused merge waits for is the Stop gate's, after the turn, and a green one woke
    nobody: the founder's `+merge` stood, and the merge waited for them to write again, which
    stops the next run if it comes while one runs (#382).

    `session_id` is the finishing chat's: a `+merge` said in another chat covers nothing here
    (decision 0201).
    """
    record = _waiting_on_a_run(ctx, branch)
    number = _as_number((record or {}).get("number"))
    if record is None or not acceptance(ctx, record, number, session_id=session_id) or blockers(
            ctx, str(record.get("base") or "main"), branch, session_id):
        return ""
    _write(ctx, {**record, WOKEN: time.time()})
    named = f"#{number}" if number else f"the pull request of {branch}"
    return (f"claude-bestpractice: the suite passed on {branch}, and nothing stands in the way of "
            f"merging {named} any longer. It waited on that run, and the "
            "founder's `+merge` that covers it stands. Merge it now, as a command of its own:\n"
            f"  gh pr merge {number or ''}".rstrip() + "\nThis is said once.")


def final_check(ctx: GitContext, here: GitContext, record: dict[str, Any], base: str, branch: str,
                session_id: str = "", transcript_path: str = "") -> tuple[list[str], Any]:
    """What stands in the way of merging `branch` (its record `record`, into `base`), judged in
    `here`, the tree the merge runs in, for the chat `session_id` of the session standing in
    `ctx`: the merge's list, and `mergecheck.judge`'s `Judged` the held merge carries.

    Asked of a merge the founder's word covers and of one it does not alike: the refusal for want
    of the word ran no final check, so a change to what decides green was put to the founder by a
    second refusal, after the `+merge` the first one asked for, and they were asked again (card
    0157).
    """
    from . import founder, mergecheck

    # A reviewer sent to the background replied where no hook heard it (#426).
    mergecheck.hear_the_reviews(here, transcript_path)
    # Their word on a finding may be in the transcript and nowhere else: sent while the session
    # worked, it reached no hook, and the word already on record covered this merge, so
    # `covered` never read it back (#268, #283).
    if findings_in(problems := blockers(here, base, branch, session_id)) \
            or awaits_the_founder(problems):
        founder.catch_up(ctx, session_id, transcript_path)
    # And what the pull request's own head and diff say: green on that commit, its base, the
    # word against its diff, its size and places, its migrations (decision 0120). `judge` reads
    # the founder's words the transcript holds, `+migration` among them, so `blockers` is asked
    # again after it (found reviewing 2.25.0); once each, since it reads the review and what
    # decides green too.
    judged = mergecheck.judge(here, record, base, branch, session_id, transcript_path)
    problems = blockers(here, base, branch, session_id)
    problems += [problem for problem in judged.problems if problem not in problems]
    return problems, judged


def found_before_the_word(problems: list[str]) -> str:
    """What a merge refused for want of the founder's `+merge` adds about the rest of its list,
    `problems`, which that refusal puts to them: "" for none. Their word sent after seeing it
    answers what it is theirs to answer (card 0157)."""
    if not problems:
        return ""
    from . import mergecheck

    listed = "\n".join(f"    - {p}" for p in problems[:6])
    theirs = [p for p in problems if not mergecheck.the_sessions(p)]
    said = f"\n  The final check found {len(problems)} thing(s) in the way as well:\n{listed}\n"
    if theirs:
        said += ("  Show them these with the rest: a `+merge` they send after seeing this "
                 "refusal takes a change to what decides green, or the independent review's "
                 "blocking verdict, off this pull request's list, and covers its diff as it "
                 "stands; a migration that loses data waits on `+migration` too.")
    if len(theirs) < len(problems):
        said += (" Each item that is not the founder's to decide says what clears it: clear "
                 "those yourself, without asking them.")
    return said.rstrip()


def merge_refusal(record: dict[str, Any], problems: list[str]) -> str:
    """Why this merge is refused, and what the model is to do instead of fixing it.

    Where every item is the session's to clear, the founder is not where it goes. Told to take
    a stopped run and a stray file to them, a session did, they answered, and their answer
    stopped the next run: the merge they had accepted was refused round and round (#309).
    """
    named = record.get("number") and f"#{record['number']}" or record.get("branch", "this branch")
    listed = "\n".join(f"  - {p}" for p in problems[:6])
    if the_sessions_to_clear(problems):
        return (
            f"claude-bestpractice: refusing to merge {named} for now — the final check found "
            f"{len(problems)} thing(s) in the way:\n{listed}\n"
            "None of them is the founder's to decide, and the word that covers this merge "
            "stands: each says what clears it, and the merge goes through once the list is "
            "empty. Put to the founder, their answer stops the next run of the suite."
        )
    if not _the_reviews(problems):
        return (
            f"claude-bestpractice: refusing to merge {named} — the final check found "
            f"{len(problems)} thing(s) in the way:\n{listed}\n"
            "Tell the founder exactly this and stop. Do NOT merge, and do NOT push changes to "
            f"make the check pass: {_WAYS_TO_GO_GREEN}\n"
            "Once they have decided, this gate allows the merge as soon as the list above is "
            f"empty.{_how_findings_are_decided(problems)}"
        )
    # The review's blocking verdict is the session's to fix, and only a push makes the fix count:
    # the verdict is judged on the pushed head. Under "do NOT push", a session held a fix
    # reviewed clean for three hours (#498, card 0170).
    said = f"Do NOT merge yet. {_FIX_AND_PUSH}.{_and_the_sessions(problems)}"
    if _the_founders(problems):
        said += (" The rest is the founder's: tell them it exactly as listed, and do NOT push "
                 f"changes to make the check pass on their items: {_WAYS_TO_GO_GREEN}")
    return (
        f"claude-bestpractice: refusing to merge {named} — the final check found "
        f"{len(problems)} thing(s) in the way:\n{listed}\n{said}\n"
        "This gate allows the merge as soon as the list above is empty."
        f"{_how_findings_are_decided(problems)}"
    )


# Why a push that makes the check pass is the founder's to decide on their items.
_WAYS_TO_GO_GREEN = ("at merge time there are several ways to go green — weaken an assertion, "
                     "widen a tolerance, revert the change that surfaced the problem — and which "
                     "one is acceptable is the founder's call, not yours.")
# What the session does about the independent review's blocking verdict. The item says how the
# next review is started (`mergecheck._how_to_review`, the one place that words it).
_FIX_AND_PUSH = ("The independent review's blocking verdict is yours to fix: fix its findings, "
                 "push the fix, and have a new reviewer read the result, as the item says")


def _the_reviews(problems: list[str]) -> list[str]:
    """The independent review's blocking verdict on a merge's list: the session's to fix and
    push, and the founder's to merge past as it stands (decision 0125)."""
    return [problem for problem in problems if problem.startswith(REVIEW_BLOCKING)]


def _and_the_sessions(problems: list[str]) -> str:
    """What a list holding the review's verdict says of the session's other items: "" for none."""
    from . import mergecheck

    yours = [problem for problem in problems if mergecheck.the_sessions(problem)]
    if not yours:
        return ""
    return (f" {len(yours)} more {'is' if len(yours) == 1 else 'are'} yours to clear: do what "
            "each says (an `independent-reviewer` started on the diff, a rebase, a run).")


def _the_founders(problems: list[str]) -> list[str]:
    """The items on a merge's list only the founder decides: a change to what decides green,
    code changed since their `+merge`, a migration that loses data. Neither the session's to
    clear nor the review's verdict, which the session fixes."""
    from . import mergecheck

    return [problem for problem in problems
            if not mergecheck.the_sessions(problem) and not problem.startswith(REVIEW_BLOCKING)]


def _how_findings_are_decided(problems: list[str]) -> str:
    """The word that takes the review findings a merge's list carries off it."""
    if not findings_in(problems):
        return ""
    return ("\nA change to what decides green, or the independent review's blocking verdict, "
            "listed here is theirs to merge past as it stands: a `+merge` they send after seeing "
            "this takes it off this pull request's list.")


def stop_demand(record: dict[str, Any], problems: list[str], accepted: bool = True) -> str:
    """The one interruption a pull request gets: merge it, or say why it cannot be.

    `accepted` is whether a `+merge` on record covers this pull request: with it and nothing in
    the way, nothing is said ("" — the founder's word is what merges it, decision 0144). The demand used to read "there is no reviewer and no approval
    step in this repository", which was true about GitHub and false about the product: the
    reviewer is the founder and the review happens in the chat. So a session that had been
    told "не кати, буду смотреть" was instructed on every turn to merge anyway, and had to
    argue its way out in writing (#140).

    It is a record, NOT a person's state of mind, and the difference is the whole of #192.
    The flag is repository-wide and names no pull request, so this text says what is on
    record and lets the reader decide whether it was meant here — it does not report that
    the founder accepted anything.
    """
    named = f"#{record['number']}" if record.get("number") else f"on {record.get('branch', '')}"
    if not problems and not accepted:
        return (
            f"claude-bestpractice: pull request {named} is open, passes every check, and is "
            "waiting for the founder rather than for you.\n"
            "Show them what changed — the outcome, not the diff — and leave it open. When "
            "they are happy they say `+merge`, and you then merge it yourself without "
            "asking again.\n"
            "This will not be raised again."
        )
    if not problems:
        # Nothing, where a `+merge` on record covers it. "Merge it now" pushed a session toward a
        # merge the founder had not named in its chat 7 times in 7 (decision 0144): the word they
        # said is what merges it, and they said it to the session, which has read it.
        return ""
    listed = "\n".join(f"  - {p}" for p in problems[:6])
    if the_sessions_to_clear(problems):
        # Theirs to clear, not the founder's: sent to the founder, the session asked them about
        # a run, and their answer stopped the run it waited for (#381, #309).
        return (
            f"claude-bestpractice: pull request {named} is open and cannot be merged yet — "
            f"the final check found {len(problems)} thing(s):\n{listed}\n"
            "None of them is the founder's to decide: each says what clears it. Clear them, "
            "and end the turn without putting this to the founder; where their `+merge` "
            "covers it, the finish after a passing run says to merge.\n"
            "This will not be raised again; it is now on the board until the pull request is "
            "merged or closed."
        )
    return (
        f"claude-bestpractice: pull request {named} is open and cannot be merged — the final "
        f"check found {len(problems)} thing(s):\n{listed}\n"
        f"{_what_to_do_with(problems)}"
        + (" Do NOT push changes to make the check pass on the founder's items — how to resolve "
           "them is their decision, because the fixes that make a branch green at merge time "
           "are often ones nobody wanted." if _the_founders(problems) else "")
        + "\n"
        "This will not be raised again; it is now on the board until the pull request is "
        f"merged or closed."
        f"{_how_findings_are_decided(problems)}"
    )


def _what_to_do_with(problems: list[str]) -> str:
    """One instruction for a list put to the founder: clear the session's own items first (a
    review it starts, a rebase, a run, the review's blocking findings fixed and pushed), then
    report the rest and stop. Said as two separate orders, "report and stop" and "do what each
    says" read as a contradiction (card 0081). The review's verdict is the session's to fix
    and push, never the founder's to be reported and stopped on (card 0170)."""
    from . import mergecheck

    yours = [problem for problem in problems if mergecheck.the_sessions(problem)]
    if not _the_reviews(problems):
        if not yours:
            return "Report exactly this to the founder and stop."
        return (f"{len(yours)} of them {'is' if len(yours) == 1 else 'are'} yours to clear, not "
                "theirs: first do what each says (an `independent-reviewer` started on the "
                "diff, a rebase, a run), then report the rest to the founder exactly as listed, "
                "and stop.")
    said = f"{_FIX_AND_PUSH}.{_and_the_sessions(problems)}"
    if _the_founders(problems):
        return f"{said} Do that first, then report the rest to the founder exactly as listed, and stop."
    return said


# Raised once per branch, and the marker is per clone rather than per session: a founder
# who says "not yet" and starts a new chat is not asking to be told again.
DEMANDS = "pull-request-demands.json"


def known(ctx: GitContext, branch: str) -> bool:
    """Has a pull request for this branch ever been recorded, in any state?

    Any state, deliberately. A merged record means the work reached the base branch, and
    a local checkout whose base is behind still counts commits on top of it — so asking
    "is one open" here would demand a second pull request for work that has already
    landed.
    """
    return _record_of(ctx, branch) is not None


def demanded(ctx: GitContext, branch: str) -> bool:
    record = store.read_json(store.tier_b(ctx, DEMANDS), default={})
    return branch in record if isinstance(record, dict) else False


def note_demand(ctx: GitContext, branch: str) -> None:
    path = store.tier_b(ctx, DEMANDS)
    record = store.read_json(path, default={})
    if not isinstance(record, dict):
        record = {}
    record[branch] = int(time.time())
    store.write_json(path, record)


# The id every "NO PULL REQUEST" item on the board is filed under, by the demand above.
MISSING_ITEM = "pr-missing-"


def close_answered(ctx: GitContext, branch: str = "") -> int:
    """Close the board's "NO PULL REQUEST" items that a pull request on record answers.
    How many; `branch` limits it to that one.

    Filed with the demand to open one and never closed once it was: the board said "NO PULL
    REQUEST for finished work on X" beside "OPEN PULL REQUESTS: #N on X" for the fourteen
    days an item is kept (#239).
    """
    from . import board

    # Filed under the branch the demand was made on, which a record names as the branch its
    # pull request was opened from where GitHub has it under another (#325).
    records = _filed_names(ctx)
    closed = 0
    for item in board.open_items(ctx, branch=branch or None, with_provenance=False, limit=None):
        if str(item.get("id", "")).startswith(MISSING_ITEM) and item.get("branch") in records:
            board.close_open_item(ctx, str(item["id"]))
            closed += 1
    return closed


# How long the Stop gate waits for GitHub to say whether a branch already has a pull request.
_GH_LOOK_SECONDS = 10


def missing(ctx: GitContext, session_id: str = "") -> tuple[str, bool] | None:
    """What the checked-out branch's finished work lacks a pull request against: (base,
    whether GitHub was asked). None when nothing is missing.

    Nothing is when one is on record, when it was already demanded, when the branch is not
    ready to open one, when everything it carries the trunk or another branch already holds
    (#274) — or when GitHub has one open, which is then recorded here so the board carries
    it and the Stop gate treats it as any other. The record only knows the pull requests a
    hook in this clone saw opened, and one opened in a terminal, on the website or from
    another clone was answered with "no pull request against main" and an order to open a
    second one (#239). Asked once per branch, and only here, where the alternative is a
    demand.

    Recorded as `session_id`'s where that chat ran the call that opened it, in this tree, as
    `_opened_by_the_chat` reads it; as no session's otherwise.
    """
    branch = ctx.branch
    if known(ctx, branch) or demanded(ctx, branch):
        return None
    from . import delivery
    from .gitctx import trunk

    base = trunk(ctx).name or "main"
    if delivery.ready(ctx, base) or not delivery.carries_its_own(ctx, base):
        return None
    listed = on_github(ctx, branch)
    if not listed:
        return base, listed is not None
    found = next((row for row in listed if row.get("baseRefName") == base), listed[0])
    # Opened by no session here, so no chat's `+merge` names it (decision 0023), unless the
    # chat whose turn this is opened it where no hook could tell which branch it was for.
    opened(ctx, branch, str(found.get("baseRefName") or base),
           _opened_by_the_chat(ctx, session_id, found),
           number=_as_number(found.get("number")), url=str(found.get("url") or ""),
           draft=found.get("isDraft") is True)
    return None


# How far GitHub's clock and this machine's may disagree, and how long after a chat runs
# `gh pr create` the pull request may appear: behind a `git push` whose hook runs the suite, the
# call outlives the time Claude Code waits for it and goes on in the background.
_CLOCKS_SECONDS = 120.0
_OPENING_SECONDS = 3600.0


def note_opening(ctx: GitContext, session_id: str, command: str, cwd: str) -> None:
    """Note that this chat ran a call that opens a pull request, in the tree of this clone the
    line runs it in, now: what `missing` reads when GitHub has a pull request no hook filed.
    Nothing on a line whose order of commands this cannot read: `(cd <tree> && gh pr create)`
    noted in the session's own tree credited this chat with whatever GitHub then listed for that
    tree's branch (card 0124)."""
    if not _read_in_order(command):
        return
    there = _tree_at(ctx, _moved_to(command, "create"), cwd)
    if there is None:
        return
    tree, now = str(there.worktree_root), time.time()

    def note(chat: dict[str, Any]) -> None:
        kept = chat.get("openings") if isinstance(chat.get("openings"), dict) else {}
        recent = {key: when for key, when in kept.items()
                  if isinstance(when, (int, float)) and now - when < _OPENING_SECONDS}
        chat["openings"] = {**recent, tree: now}
    _rewrite_shown(ctx, session_id, note)


def _opened_by_the_chat(ctx: GitContext, session_id: str, found: dict[str, Any]) -> str:
    """`session_id` where its chat ran `gh pr create` in this tree shortly before GitHub says
    `found` was created; "" otherwise.

    The session opened #1140 itself, minutes before, from its own tree, and the pull request
    went on record as found on GitHub and opened by no session here: on a line that made the
    branch before opening it, the hook that files the opening had read the branch the session
    stood on, which had its own. The founder's `+merge` then named it nowhere (#295).
    """
    if not session_id:
        return ""
    openings = _chat(ctx, session_id).get("openings")
    at = openings.get(str(ctx.worktree_root)) if isinstance(openings, dict) else None
    created = _github_time(found.get("createdAt"))
    if not isinstance(at, (int, float)) or not created:
        return ""
    return session_id if at - _CLOCKS_SECONDS <= created <= at + _OPENING_SECONDS else ""


def _github_time(raw: Any) -> float:
    """A moment as GitHub writes it, `2026-11-03T10:46:04Z`, in seconds; 0.0 where it is not one."""
    from datetime import datetime

    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def on_github(ctx: GitContext, branch: str) -> list[dict[str, Any]] | None:
    """The open pull requests GitHub has from `branch`. None when it could not be asked.

    Through `gh`, where the founder's own credentials already are, with a deadline: a `gh`
    that hung once held `claude-bp status` for a minute. Unknown is an answer, and the
    caller says so rather than guessing either way.
    """
    return _gh_rows(ctx, ["pr", "list", "--head", branch, "--state", "open",
                          "--json", "number,url,isDraft,baseRefName,createdAt"])


def decline(ctx: GitContext, chat: str) -> None:
    """Record the founder's `+nopr`, said in `chat` (a harness id, or `config.ANY_CHAT`), about
    the branch checked out where that chat works. A branch name holds no colon (git refuses one),
    so `branch:chat` reads back whole."""
    config.pool_word(ctx, config.APPROVE_NOPR, f"{ctx.branch}:{chat}")


def declined(ctx: GitContext, chat: str) -> bool:
    """Did the founder say `+nopr` in `chat` while the checked-out branch was this one? A word
    recorded where no chat was known stands for every chat on that branch."""
    said = (config.asked_for(ctx, config.APPROVE_NOPR) or "").split()
    return any(f"{ctx.branch}:{who}" in said for who in {chat, config.ANY_CHAT} if who)


def open_demand(branch: str, base: str, asked: bool = True, accepted: bool = False) -> str:
    """The turn ended with finished work that never became a pull request.

    The measured shape is not an agent that forgets. It is an agent that asks — the idea,
    the checks and the commits all went past the founder in the chat, and then the last
    step arrived as a question they had already answered three times over. Opening one is
    this plugin's own convention, so asking about it is the plugin making the founder
    confirm its own rule, and the vouch in `pre-tool` means there is not even a permission
    prompt left to hide behind.

    It says what it knows and nothing past it. `asked` is whether GitHub answered, and the
    text claims no more than that. Opening is the session's, the merge is the founder's
    word (decision 0010), and `accepted` is whether a `+merge` is on record. It used to end
    with "merge it yourself once the checks pass", and it said so over a draft the founder
    had asked to pause (#239).
    """
    where = (" or on GitHub" if asked else
             f"; GitHub could not be asked, so if one was opened elsewhere, "
             f"`gh pr list --head {branch}` shows it and there is nothing to open")
    merge = (
        "A `+merge` is on record in this repository, and the record cannot say what the "
        "founder had in mind: if it was meant for this work, merge it once the checks pass; "
        "if not, show them what changed and leave it open."
        if accepted else
        "Then show the founder what changed and leave it open: it is merged on their "
        "`+merge`, not on green checks."
    )
    return (
        f"claude-bestpractice: {branch} carries committed work that passes every check, and no "
        f"pull request for it against {base} is on record here{where}.\n"
        "Open it now, and do not ask whether to: this repository's convention is "
        "commit -> pull request -> merge, this gate approves opening one without a prompt, "
        "and a question the founder has already answered by asking for the work is not a "
        "decision they own:\n"
        f"  gh pr create --base {base} --fill\n"
        "If the founder has paused this work, add `--draft`: a draft is left alone until it "
        "is marked ready. `claude-bp-ship --pr` opens one with a body written for them. "
        "A founder who wants none for this branch says `+nopr`, typed in this chat.\n"
        f"{merge}\n"
        "This will not be raised again for this branch."
    )


# How many open pull requests the board names by number; the rest are counted.
BOARD_ROWS = 3


def on_board(ctx: GitContext) -> list[dict[str, Any]]:
    """The open pull requests the board names, newest first."""
    return outstanding(ctx)[:BOARD_ROWS]


def line(ctx: GitContext) -> str:
    """The board's reminder that a pull request is still waiting. Empty when none is."""
    live = outstanding(ctx)
    if not live:
        return ""
    folded = superseded(ctx, live)
    shown = []
    for row in live[:BOARD_ROWS]:
        named = f"#{row['number']}" if row.get("number") else str(row.get("branch", ""))
        state = "blocked" if row.get("blockers") else "ready to merge"
        if row.get("draft"):
            state = "draft"
        if row.get("branch") in folded:
            state = superseded_state(row, folded[str(row["branch"])])
        shown.append(f"{named} on {row.get('branch', '')} ({state}){opened_by(ctx, row)}")
    more = f" (+{len(live) - BOARD_ROWS} more)" if len(live) > BOARD_ROWS else ""
    return "OPEN PULL REQUESTS: " + "; ".join(shown) + more


def opened_by(ctx: GitContext, row: dict) -> str:
    """`, by <the chat that opened it>` for a pull-request row, or "" where nothing says.

    The board listed a pull request and not who had it, so asking about one meant asking
    every live chat (#253). By name where the chat is known, by id where only that is.
    """
    from . import sessions

    opener = str(row.get("session_id") or "")
    return f", by {sessions.called(ctx, opener)}" if opener else ""


def opens_a_pull_request(tool_name: str, command: str) -> bool:
    return bool(
        _OPENS_TOOL.search(tool_name)
        or _gh_subcommand(command, "create", _OPENS_SHELL, any_shape=True) is not None
    )


def _number(found) -> int:
    """The pull request number out of either shape `_merge_call` returns.

    A list is argv, where the number is what the merge names, by number or by URL; a match
    object is the fallback regex, which captured it by name.
    """
    if isinstance(found, list):
        selector = _merge_selector(found)
        return int(selector) if selector.isdigit() else number_in(selector) if selector else 0
    return int(found.group("number") or 0)


def merge_target(tool_name: str, command: str, tool_input: dict[str, Any]) -> int | None:
    """The pull request number this call would merge, or None if it is not a merge.

    Zero means "a merge, but of a pull request we cannot name" — `gh pr merge` with no
    number merges whatever belongs to the current branch, which is the common shape.
    """
    if _MERGES_TOOL.search(tool_name):
        try:
            return int(tool_input.get("pullNumber") or 0)
        except (TypeError, ValueError):
            return 0
    found = _merge_call(command)
    if not found:
        return None
    return _number(found)


def _merge_call(command: str, depth: int = 0):
    """The `gh pr merge` this line runs, as `_gh_subcommand` hands one back; None for none.
    `depth`: how many gh aliases deep the line is (`_aliased_merges`).

    Asking for its help or switching auto-merge off merges nothing, and both were refused for
    want of the founder's `+merge`.
    """
    from . import shellcmd

    if not shellcmd.commands(command):
        return _MERGES_SHELL.search(shellcmd.outside_quotes(command))
    merging = (argv for argv in [*shellcmd.runs(command, "gh", "pr", "merge"),
                                 *_aliased_merges(command, depth)] if _merges(argv))
    return next(merging, None)


# gh's own commands, which an alias of the same name never shadows.
_GH_COMMANDS = frozenset({
    "alias", "api", "attestation", "auth", "browse", "cache", "co", "codespace", "completion",
    "config", "extension", "gist", "gpg-key", "help", "issue", "label", "org", "pr", "project",
    "release", "repo", "ruleset", "run", "search", "secret", "ssh-key", "status", "variable",
    "version", "workflow", "agent-task", "preview", "copilot",
})


def _aliased_merges(command: str, depth: int = 0) -> list[list[str]]:
    """Each merge this line makes through a gh alias, as the `gh pr merge …` it runs: an alias
    the line calls, expanded from gh's own table (`_gh_aliases`) or from a `gh alias set` earlier
    on the line, and a `gh alias set` whose expansion merges, which is a merge set up to run on a
    word given for something else (`gh alias set mm "pr merge" && gh mm 12`). `depth`: how many
    shell aliases deep this line already is (`_expansion_merges`)."""
    from . import shellcmd

    found: list[list[str]] = []
    made: dict[str, str] = {}
    table: list[dict[str, str]] = []
    for each in shellcmd.parse(command or "").commands:
        argv = shellcmd.unwrapped(each.argv())
        if len(argv) > 1 and shellcmd.program_name(argv[0]) == "gh":
            found += _merges_through_alias(argv, made, table, depth)
    return found


def _merges_through_alias(argv: list[str], made: dict[str, str], table: list,
                          depth: int) -> list[list[str]]:
    """`_aliased_merges` for one `gh` call: `made` holds the aliases set earlier on the line, and
    `table` gh's own, read once, the first time a call needs it."""
    if argv[1:3] == ["alias", "set"] and len(argv) > 4:
        made[argv[3]] = argv[4]
        return [["gh", "pr", "merge"]] if _expansion_merges(argv[4], [], depth) else []
    if argv[1] in _GH_COMMANDS:
        return []
    expansion = _alias_expansion(argv[1], made, table)
    if expansion and _expansion_merges(expansion, argv[2:], depth):
        return [_as_a_merge(expansion, argv[2:])]
    return []


def _alias_expansion(name: str, made: dict[str, str], table: list) -> str:
    """What gh alias `name` expands to: one set earlier on the line, else gh's own table, read the
    first time a call needs it; "" for none."""
    if name not in made and not table:
        table.append(_gh_aliases())
    return made.get(name) or (table[0] if table else {}).get(name, "")


def _expansion_merges(expansion: str, args: list[str], depth: int) -> bool:
    """Does a gh alias's expansion, called with `args`, merge: `pr merge`, a merge through
    `gh api`, or a shell alias (`!…`) whose line does either? A shell alias runs gh again,
    and `mm: !gh mm` runs itself: past `shellcmd.MOST_WRAPPERS` aliases deep it is read as a
    merge, never followed further (it raised RecursionError in the gate, #437)."""
    if expansion.startswith("!"):
        if depth >= shellcmd.MOST_WRAPPERS:
            return True
        line = " ".join([expansion[1:], *map(shlex.quote, args)])
        return bool(_merge_line(line, depth + 1) or _merge_call(line, depth + 1))
    words = expansion.split()
    return words[:2] == ["pr", "merge"] or (words[:1] == ["api"] and "merge" in expansion)


def _as_a_merge(expansion: str, args: list[str]) -> list[str]:
    """The `gh pr merge` an alias that merges runs, its own words and the caller's after them."""
    words = expansion.split()
    if words[:2] == ["pr", "merge"]:
        return ["gh", *words, *args]
    return ["gh", "pr", "merge", *[arg for arg in args if arg.isdigit()][:1]]


def _gh_aliases() -> dict[str, str]:
    """gh's own alias table: what `gh alias list` prints, or where gh cannot be run, the
    `aliases:` of its `config.yml` (under `GH_CONFIG_DIR`, else `$XDG_CONFIG_HOME/gh` or
    `~/.config/gh`)."""
    listed = _gh_alias_list()
    if listed is not None:
        return listed
    home = os.environ.get("GH_CONFIG_DIR") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "gh")
    try:
        lines = Path(home, "config.yml").read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    start = next((at for at, line in enumerate(lines) if line.rstrip() == "aliases:"), None)
    if start is None:
        return {}
    block = []
    for line in lines[start + 1:]:
        if line and not line[0].isspace():
            break
        block.append(line.strip())
    return _alias_lines(block)


def _gh_alias_list() -> dict[str, str] | None:
    """What `gh alias list` prints, or None where gh cannot be run here."""
    try:
        done = subprocess.run(["gh", "alias", "list"], capture_output=True, encoding="utf-8",
                              errors="replace", timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        # No gh to ask: the caller reads gh's config.yml instead, the table gh itself reads.
        return None
    return _alias_lines(done.stdout.splitlines()) if done.returncode == 0 else None


def _alias_lines(lines: list[str]) -> dict[str, str]:
    """`name: expansion` lines, as `gh alias list` and `config.yml` write them, quotes taken off."""
    table = {}
    for line in lines:
        name, colon, expansion = line.partition(":")
        if colon and name.strip():
            table[name.strip().strip("'\"")] = expansion.strip().strip("'\"")
    return table


def _merges(argv: list[str]) -> bool:
    """Does this `gh pr merge` merge, rather than print its help or switch auto-merge off?

    Asked of its flags, not its words: `--subject --help` is a subject, and that merge merges.
    """
    return not {"--help", "-h", "--disable-auto"}.intersection(_merge_arguments(argv)[0])


def _merge_selector(argv: list[str]) -> str:
    """What a `gh pr merge` names: a number, a URL or a branch, or "" for none."""
    positional = _merge_arguments(argv)[1]
    return positional[0] if positional else ""


def _merge_arguments(argv: list[str]) -> tuple[list[str], list[str]]:
    """The flags of a `gh pr merge`, and the words it names a pull request with.

    Read as `gh` reads them, past the values its flags take and past redirections, which it is
    never handed: `--squash 2>&1` named pull request #2, the `2` being where its errors went,
    and `-t 5 48` merged #5.
    """
    from . import shellcmd

    flags: list[str] = []
    positional: list[str] = []
    words = iter(shellcmd.without_redirections(argv[3:]))
    for word in words:
        if not word.startswith("-"):
            positional.append(word)
            continue
        flags.append(word)
        if _takes_value(word):
            next(words, None)
    return flags, positional


def _takes_value(word: str) -> bool:
    """Does this `gh pr merge` flag take the next word as its value? `-st` does, `-tb` holds
    its own."""
    if word in _MERGE_VALUE_FLAGS:
        return True
    if not word.startswith("-") or word.startswith("--"):
        return False
    first = next((at for at, letter in enumerate(word) if letter in _MERGE_VALUE_LETTERS), -1)
    return first == len(word) - 1


def merge_line(tool_name: str, command: str) -> str:
    """Why this shell line's merge cannot be judged as it is written; "" when it can, or when
    it merges nothing.

    A merge is judged before it runs and finished on its own result (decision 0038), and the
    judging read the first `gh pr merge` on a line and nothing else. So the second of two went
    through on the first one's word and checks, with the plugin's own approval and no prompt,
    and a merge in a loop or behind `sh -c` was no merge at all. A line that merges has to be
    one merge, written so that what it merges and whether it merged can both be read
    (decision 0040).
    """
    return _merge_line(command) if tool_name == "Bash" else ""


def _merge_line(command: str, depth: int = 0) -> str:
    """`merge_line` of a shell line `depth` gh aliases deep (`_aliased_merges`)."""
    if "merge" not in command.lower():
        return ""
    from . import shellcmd

    if _merge_hidden(command):
        return _UNREADABLE_MERGE
    merges = [argv for argv in [*shellcmd.runs(command, "gh", "pr", "merge"),
                                *_aliased_merges(command, depth)] if _merges(argv)]
    if len(merges) > 1:
        return _several_merges(merges)
    return _as_written(merges[0]) if merges else ""


def _as_written(argv: list[str]) -> str:
    """Why the one merge on this line cannot be judged as it is written; "" when it can. What
    the line does around it is no reason: a line whose status is not the merge's is settled on
    GitHub's word, not on that status (`merged_as_held`, decision 0145)."""
    selector = _merge_selector(argv)
    if selector and not selector.isdigit() and not number_in(selector):
        return _nameless_merge(argv, selector)
    return ""


def _merge_hidden(command: str) -> bool:
    """Does this line merge somewhere a plain `gh pr merge` would not be read?"""
    from . import shellcmd

    if not shellcmd.commands(command):
        return (bool(_MERGES_SHELL.search(shellcmd.outside_quotes(command)))
                or _api_merge_written(command))
    if shellcmd.hidden(command, "gh", "pr", "merge"):
        return True
    if shellcmd.hidden(command, "gh", "api"):
        return _api_merge_written(command)
    calls = shellcmd.runs(command, "gh", "api")
    return bool(calls) and (bool(_API_MERGE_MUTATION.search(command)) or
                            any(_api_merges(argv) for argv in calls))


def _api_merge_written(command: str) -> bool:
    """Does this line call `gh api` and write a merge for it anywhere: a mutation that merges, or
    a pull request's merge endpoint? Asked where the call itself cannot be read."""
    return bool(re.search(r"\bgh\s+api\b", command)) and bool(
        _API_MERGE_MUTATION.search(command) or _API_MERGE_ENDPOINT.search(command)
        or _API_BRANCH_MERGE_ENDPOINT.search(command))


def _api_merges(argv: list[str]) -> bool:
    """Does this `gh api` call write to a pull request's merge endpoint? A GET of it only asks
    whether one was merged, and a mutation is looked for in the whole line, where a document
    or a substitution holds it as often as a word does."""
    words = argv[2:]
    if _api_sent_as(words, "PUT") and any(_API_MERGE_PATH.search(word) for word in words):
        return True
    posts = _api_sent_as(words, "POST") or any(_api_field(word) for word in words)
    return posts and any(_API_BRANCH_MERGE.search(word) for word in words)


def _api_sent_as(words: list[str], method: str) -> bool:
    """Does a `gh api` call with these words name this HTTP method, however it is written?"""
    return any(word.upper() in (f"-X{method}", f"-X={method}", f"--METHOD={method}") or
               (word in ("-X", "--method") and nxt.upper() == method)
               for word, nxt in zip(words, [*words[1:], ""]))


def _api_field(word: str) -> bool:
    """Is this word a field or a body handed to `gh api`, which makes the call a POST?"""
    return (word in _API_FIELDS or word.startswith(("--field=", "--raw-field=", "--input="))
            or (len(word) > 2 and word[:2] in ("-f", "-F")))


# A merge commit keeps the commits it merges reachable from the trunk, and Claude Code removes an
# agent's worktree only when its commits are; a squash kept every one (card 0148). A repository may
# allow no merge commit, or a branch rule requiring linear history may refuse one while `gh repo
# view` still says it is allowed, so every `--merge` this plugin names says what to type there.
NO_MERGE_COMMIT = ("Where the repository allows no merge commit, or the trunk requires linear "
                   "history, `--squash` (or `--rebase` where only that is allowed) instead.")


_UNREADABLE_MERGE = (
    "claude-bestpractice: this line merges where this gate cannot read which pull request it "
    "merges, or whether it merged: in a loop, a condition or a group, through `xargs`, `eval`, "
    "`exec`, `sudo` or a shell's `-c`, in a document or a here-string a shell runs, inside "
    "`$(…)`, or through `gh api`. A merge is judged against the founder's word and its own "
    "checks before it runs, and finished on its own result after, so it has to be a command "
    "of its own, one pull request per call:\n"
    "  gh pr merge <number> --merge\n"
    f"{NO_MERGE_COMMIT}\n"
    "A `+merge` that covers several pull requests covers each of them this way."
)


def _as_a_call(argv: list[str]) -> str:
    """A merge as it can be run on its own: its own words, redirections left off."""
    from . import shellcmd

    return shlex.join(argv[:3] + shellcmd.without_redirections(argv[3:]))


def _several_merges(merges: list[list[str]]) -> str:
    listed = "\n".join(f"  {_as_a_call(argv)}" for argv in merges[:6])
    return (
        f"claude-bestpractice: this line runs {len(merges)} merges, and this gate judges one: "
        "each is checked against the founder's word and its own checks before it runs and "
        "finished on its own result after, and one call has one result. Run each as its own "
        f"call:\n{listed}\n"
        "A `+merge` that covers them covers each of them this way."
    )


def _nameless_merge(argv: list[str], selector: str) -> str:
    if "$" in selector:
        name = (f"through `{selector}`, which the shell expands where this gate cannot see. "
                "Write the number out:\n")
    else:
        name = (f"by its branch, `{selector}`. Ask for its number, then merge by it:\n"
                f"  gh pr view {shlex.quote(selector)} --json number --jq .number\n")
    return (
        f"claude-bestpractice: `{_as_a_call(argv)}` names its pull request {name}"
        "  gh pr merge <number> --merge\n"
        f"{NO_MERGE_COMMIT}\n"
        "This gate knows a pull request by its number, or by the branch checked out where the "
        "merge runs when it names none."
    )


def merged_as_held(ctx: GitContext, tool_name: str, command: str, merge: dict[str, Any]) -> bool:
    """Whether the merge held under a call that succeeded did merge (or queue), so it is finished.

    The call's success where its status is the merge's own: a tool's result, a shell line whose
    status nothing after the merge stands in for. Where something does (`| tail`, `; gh pr view`,
    `|| true`, a `&`), the call can succeed when the merge did not, and GitHub is asked; where it
    cannot answer, nothing is finished, and `reconcile` settles the record once the trunk holds
    the work. The refusal of such lines this replaces was wrong 57 times of 65 (decision 0145).
    """
    from . import shellcmd

    found = _merge_call(command) if tool_name == "Bash" else None
    if not isinstance(found, list) or not shellcmd.masked_by(command, found):
        return True
    return _github_says_merged(ctx, merge)


def _github_says_merged(ctx: GitContext, merge: dict[str, Any]) -> bool:
    """Does GitHub say the pull request `merge` names is merged, or queued to merge when the
    merge only asked for that? False where it cannot be asked or does not say."""
    import json
    import shutil

    gh = shutil.which("gh")
    selector = str(_as_number(merge.get("number")) or merge.get("head") or merge.get("branch") or "")
    if not gh or not selector:
        return False
    try:
        proc = subprocess.run([gh, "pr", "view", selector, "--json", "state,autoMergeRequest"],
                              cwd=str(ctx.worktree_root), stdin=subprocess.DEVNULL,
                              capture_output=True, encoding="utf-8", errors="replace",
                              timeout=_GH_LOOK_SECONDS, check=False)
        said = json.loads(proc.stdout or "{}") if proc.returncode == 0 else {}
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    if not isinstance(said, dict):
        return False
    return said.get("state") == "MERGED" or bool(merge.get("queued") and said.get("autoMergeRequest"))


def head_of(tool_name: str, command: str, tool_input: dict[str, Any], cwd: str = "") -> str:
    """The branch the pull request is actually opened FROM, or "" when it cannot be told.

    The session's own branch was used before, and for the one session that coordinates —
    reading pull requests, merging, releasing, from the main checkout the worktree rule
    leaves it in — that is `main`. Every pull request it opened was filed as being ON the
    base branch, and "no commits on top of main" is then unsatisfiable rather than strict:
    a branch cannot gain commits over itself (#79).

    Three sources, in order of authority: the structured tool says `head` outright, `gh`
    accepts `--head`, and `cd <tree> && gh pr create` means the branch of that tree, which
    `opening` reads as GitHub does: by the branch it is pushed as.
    """
    return _named_head(tool_name, command, tool_input) or (
        "" if _OPENS_TOOL.search(tool_name) else _branch_where(command, "create", cwd))


def _named_head(tool_name: str, command: str, tool_input: dict[str, Any]) -> str:
    """The head a call that opens a pull request names outright: the tool's `head`, `--head`, in
    whatever shell shape holds the `gh pr create`. `owner:branch`, a fork's spelling, is the
    branch: git refuses a colon in a branch name.

    #477 was opened with `(cd <tree> && gh pr create --head fix/founder-defaults-delegation …)`;
    nothing was read inside the parentheses, and it was filed under the branch the session stood
    on, which the trunk already held: settled as merged while GitHub had it open (card 0124).
    """
    named = str(tool_input.get("head") or "") if _OPENS_TOOL.search(tool_name) \
        else _create_option(command, "--head", "-H")
    return named.rpartition(":")[2]


# ---------------------------------------------------------------------------------------------
# A stack: pull requests opened into another's branch (#366, #293, #329).
#
# GitHub closes a pull request whose base branch is deleted, and never reopens it. A stack is
# landed by moving the next pull request onto the trunk BEFORE the one below it merges with its
# branch deleted; `claude-bp-ship --stack` prints that order one step a call, and the merge gate
# refuses a deletion that would close one.

# `gh pr edit`'s flags that take the next word as their value.
_EDIT_VALUE_FLAGS = frozenset({
    "--add-assignee", "--add-label", "--add-project", "--add-reviewer", "--base", "-B",
    "--body", "-b", "--body-file", "-F", "--milestone", "-m", "--remove-assignee",
    "--remove-label", "--remove-project", "--remove-reviewer", "--title", "-t", "--repo", "-R"})


def retargeted(tool_name: str, command: str,
               tool_input: dict[str, Any]) -> tuple[int, str, str] | None:
    """(number, base, branch) a call moves a pull request onto a base with: `gh pr edit <n>
    --base <b>`, or the GitHub tool's update naming `base`. The pull request is named by
    number, or by its branch where the call names one (`gh pr edit feat-a --base main`); 0 and
    "" for the current branch's. None for a call that moves none."""
    if _CLOSES_TOOL.search(tool_name):
        return _retargeted_by_the_tool(tool_input)
    from . import shellcmd

    for argv in shellcmd.runs(command, "gh", "pr", "edit"):
        number, base, branch = _edit_words(shellcmd.without_redirections(argv[3:]))
        if base:
            return number, base, branch
    return None


def _retargeted_by_the_tool(tool_input: dict[str, Any]) -> tuple[int, str, str] | None:
    base = str(tool_input.get("base") or "")
    try:
        number = int(tool_input.get("pullNumber") or 0)
    except (TypeError, ValueError):
        number = 0
    return (number, base, "") if base and number else None


def _edit_words(argv: list[str]) -> tuple[int, str, str]:
    """What a `gh pr edit` names, by number (0 for none) or by branch ("" for none), and the base
    it moves it onto, `-B main`, `-Bmain`, `--base main` or `--base=main`."""
    base, selector = "", ""
    words = iter(argv)
    for word in words:
        given = _base_given(word, words)
        if given is not None:
            base = given
        elif word in _EDIT_VALUE_FLAGS:
            next(words, None)
        elif not word.startswith("-") and not selector:
            selector = word
    number = int(selector) if selector.isdigit() else number_in(selector) if selector else 0
    return number, base, "" if number or not selector else selector


def _base_given(word: str, words) -> str | None:
    """The base a `gh pr edit` word gives, taking its value from `words` where it is the next
    one; None for a word that gives none."""
    if word in ("--base", "-B"):
        return next(words, "") or ""
    if word.startswith("--base="):
        return word.split("=", 1)[1]
    return word[2:] if word.startswith("-B") and len(word) > 2 else None


def retarget(ctx: GitContext, number: int, base: str, branch: str = "") -> bool:
    """Write that the pull request numbered `number` (the one of `branch` for 0) is now opened
    into `base`. Whether a record changed: none here records it, or it said so already."""
    found = _record_numbered(ctx, number) if number else (_record_of(ctx, branch) if branch else None)
    if not found or found.get("into") == base:
        return False
    _write(ctx, {**found, "into": base})
    return True


def stacked_on(ctx: GitContext, branch: str) -> list[dict[str, Any]]:
    """The open pull requests recorded here as opened into `branch`, lowest number first."""
    if not branch:
        return []
    above = [row for row in _records(ctx).values()
             if row.get("state") == OPEN and row.get("into") == branch
             and branch not in (row.get("branch"), row.get(LOCAL))]
    return sorted(above, key=lambda row: int(row.get("number") or 0))


def strands_a_stack(ctx: GitContext, tool_name: str, command: str, number: int | None,
                    branch: str, trunk: str) -> str:
    """Why this line would close a pull request of a stack, or "": a merge that deletes its branch
    (`--delete-branch`, `-d`), or a push that deletes one (`--delete`, `:<branch>`), while a
    pull request recorded here is opened into that branch. `branch` is the one checked out where
    the line runs, for a merge that names no number."""
    if tool_name != "Bash":
        return ""
    from . import shellcmd

    from . import gitpolicy

    deleted = _deleted_by_the_merge(ctx, command, number, branch, trunk)
    # Past `-C`, `-c` and the rest of git's own options, as the push gate reads a push.
    for argv in shellcmd.commands(command):
        _pointed, verb, args = gitpolicy.split_git(argv)
        if verb == "push":
            deleted += [(name, trunk) for name in _pushed_deletions(args)]
    for head, onto in deleted:
        # The trunk itself is the push gate's: a refusal here would name moving onto it.
        above = stacked_on(ctx, head) if head not in (onto, trunk) else []
        if above:
            return _stranded_refusal(head, onto, above)
    return ""


def _deleted_by_the_merge(ctx: GitContext, command: str, number: int | None, branch: str,
                          trunk: str) -> list[tuple[str, str]]:
    """(branch, the base it was opened into) a `gh pr merge --delete-branch` deletes, or none."""
    call = _merge_call(command)
    if not isinstance(call, list) or not any(map(_deletes_the_branch, _merge_arguments(call)[0])):
        return []
    record = _record_numbered(ctx, number) if number else (_record_of(ctx, branch) or {})
    head = str(record.get("branch") or ("" if number else branch))
    onto = str(record.get("into") or record.get("base") or trunk)
    return [(head, onto)] if head else []


def _record_numbered(ctx: GitContext, number: int) -> dict[str, Any]:
    """The record of the pull request numbered `number`, or an empty one."""
    return next((row for row in _records(ctx).values() if row.get("number") == number), {})


def _stranded_refusal(head: str, onto: str, above: list[dict[str, Any]]) -> str:
    one = len(above) == 1
    named = ", ".join(f"#{row.get('number')}" if row.get("number") else f"`{row['branch']}`"
                      for row in above)
    moves = "\n".join(f"  gh pr edit {row.get('number') or '<number of ' + row['branch'] + '>'} "
                      f"--base {onto}" for row in above)
    return (f"claude-bestpractice: this line deletes `{head}`, and {named} here "
            f"{'is' if one else 'are'} opened into it. GitHub closes a pull request whose base "
            "branch is deleted and never reopens it, so the stack above would be lost (#293, "
            f"#329). Move {'it' if one else 'them'} onto `{onto}` first, then run this line "
            f"again:\n{moves}\n"
            "  `claude-bp-ship --stack` lands a whole stack in this order, one step a call.")


def _deletes_the_branch(flag: str) -> bool:
    """Is this `gh pr merge` flag `--delete-branch`, or a short group holding `d` before any
    letter that takes a value: `-d`, `-sd`, `-ds`, never `-td`, whose `d` is the subject."""
    if flag == "--delete-branch":
        return True
    if not flag.startswith("-") or flag.startswith("--"):
        return False
    for letter in flag[1:]:
        if letter == "d":
            return True
        if letter in _MERGE_VALUE_LETTERS:
            return False
    return False


# `git push` options that take the next word as their value.
_PUSH_VALUE_OPTIONS = frozenset({"-o", "--push-option", "--repo", "--receive-pack", "--exec"})


def _push_word(word: str) -> str:
    """What one word of a `git push` is: an option taking the next word (`value`), one that
    deletes (`delete`: `--delete`, `-d`, a short group with `d` before any `o`), a `name`
    (the remote, a refspec), or any other option ("")."""
    letters = word[1:] if word[:1] == "-" and word[1:2] != "-" else ""
    if word in _PUSH_VALUE_OPTIONS or (letters.endswith("o") and "d" not in letters):
        return "value"
    if word == "--delete" or "d" in letters.partition("o")[0]:
        return "delete"
    return "" if word.startswith("-") else "name"


def _pushed_deletions(args: list[str]) -> list[str]:
    """The remote branches a `git push` deletes, from its own arguments: every name after
    `--delete`, `-d` or a short group holding `d` (`-fd`), past the remote, and every
    `:<branch>` refspec. An option's value is no name."""
    words, deleting, names = iter(a for a in args if a), False, []
    for word in words:
        kind = _push_word(word)
        if kind == "value":
            next(words, None)
        deleting = deleting or kind == "delete"
        names += [word] if kind == "name" else []
    if deleting:
        return [name.removeprefix("refs/heads/") for name in names[1:]]
    return [word[1:].removeprefix("refs/heads/") for word in names[1:]
            if word.startswith(":") and len(word) > 1]


def base_of(tool_name: str, command: str, tool_input: dict[str, Any]) -> str:
    """The branch the pull request is opened INTO, as the call names it; "" where it names none,
    which is the repository's default branch.

    A stack's pull request is opened into the branch below it, and only the trunk was on
    record: a pull request GitHub closed when that branch went, opened again into the trunk,
    read as one into the branch it had always been opened into (#293).
    """
    if _OPENS_TOOL.search(tool_name):
        return str(tool_input.get("base") or "")
    return _create_option(command, "--base", "-B")


def _create_option(command: str, long: str, short: str) -> str:
    """What a `gh pr create` on this line gives an option, `--head` or `-H`; "" where none. Read in
    any shell shape: a subshell, a `{ }` group, an `if`, a loop, a `case` (card 0124)."""
    from . import shellcmd

    for argv in shellcmd.runs(command, "gh", "pr", "create", any_shape=True):
        for index, token in enumerate(argv):
            if token in (long, short) and index + 1 < len(argv):
                return argv[index + 1]
            if token.startswith(f"{long}="):
                return token.split("=", 1)[1]
    return ""


def opened_from(ctx: GitContext, tool_name: str, command: str, tool_input: dict[str, Any],
                cwd: str) -> str:
    """The branch a pull request this call opens is recorded on. "" when it cannot be told."""
    return opening(ctx, tool_name, command, tool_input, cwd)[0]


def opening(ctx: GitContext, tool_name: str, command: str, tool_input: dict[str, Any],
            cwd: str) -> tuple[str, str]:
    """(head, local) of a pull request this call opens: the head GitHub opens it on, which its
    record is filed under, and the branch of this clone it is opened from where that is named
    otherwise, else "". ("", "") when it cannot be told.

    The session's own branch only when the call names no other place: on a line that moves
    into a tree this cannot name, that branch is the one certainly wrong answer (#248), and so
    it is on a line that switches to a branch this cannot name (#295).

    A head the call names is GitHub's as written. Named by no `--head`, `gh` opens it on the
    branch the local one is pushed as, and `git push -u origin tmp/x:fix/y` pushes `tmp/x` as
    `fix/y`: filed under `tmp/x`, the pull request read as closed once that local branch was
    deleted, with GitHub still holding it open (#325).

    Named by no `--head` on a line whose order of commands this cannot read — a subshell, a
    `case`, a function — it is filed nowhere: inside `( )` the `cd` before it was never seen, and
    the branch the session stood on is the one certainly wrong answer (card 0124). The Stop's
    look at GitHub (`missing`) can file it later.
    """
    named = _named_head(tool_name, command, tool_input)
    if named:
        return named, ""
    if not _OPENS_TOOL.search(tool_name) and not _read_in_order(command):
        return "", ""
    local = _branch_where(command, "create", cwd) or (
        "" if _elsewhere_on_the_line(command, "create", cwd) else ctx.branch)
    head = _pushed_as(ctx, local, base_of(tool_name, command, tool_input))
    return (head, local) if head and head != local else (local, "")


def _pushed_as(ctx: GitContext, branch: str, base: str = "") -> str:
    """The branch of the remote that local `branch` is pushed as and stands level with: where
    `git push` sends it, else what it tracks. "" where neither holds its commit.

    The way `gh pr create` names the head it opens a pull request on: `@{push}` first, then the
    upstream whose copy is the commit it would propose. Level with it, because a branch cut from
    `origin/main` tracks `main` until it gains a commit, and the trunk or the base is never the
    head of a pull request into it.
    """
    from .gitctx import _status, trunk

    fields = ("%(refname)", "%(push)", "%(push:remotename)", "%(push:track)",
              "%(upstream)", "%(upstream:remotename)", "%(upstream:track)")
    listed = _status(["for-each-ref", f"--format={chr(9).join(fields)}", f"refs/heads/{branch}"],
                     ctx.worktree_root)[1]
    # The line of this branch alone: the pattern also lists the branches under its name. Padded,
    # because git's output comes back stripped, and with it the empty fields that end a line.
    row = next(((line.split("\t") + [""] * len(fields))[:len(fields)]
                for line in listed.splitlines() if line.startswith(f"refs/heads/{branch}\t")), None)
    if row is None:
        return ""
    for ref, remote, track in (row[1:4], row[4:7]):
        prefix = f"refs/remotes/{remote}/"
        name = ref[len(prefix):] if ref.startswith(prefix) else ""
        if name and not track and name not in (trunk(ctx).name, base):
            return name
    return ""


def merged_in(ctx: GitContext, command: str, cwd: str) -> GitContext | None:
    """The working tree a `gh pr merge` on this line runs in: `ctx`'s own, or the tree of this
    clone a `cd` before it moves to. None when that is a place this cannot name, or not a
    working tree of this clone.

    `gh pr merge` with no number merges the pull request of the branch checked out where it
    runs. The tree the session stood in was judged instead, so `cd <tree> && gh pr merge`
    merged that tree's pull request as the session's own: judged by its blockers, its word
    spent, its record settled as merged (#248).
    """
    return _tree_at(ctx, _moved_to(command, "merge"), cwd)


def _tree_at(ctx: GitContext, moved: str, cwd: str) -> GitContext | None:
    """The working tree of this clone at `cwd` moved by the `cd`s `moved` joins, or None for a
    place only the shell can name, as `cd $TREE` is, or another clone's."""
    if "$" in moved or "`" in moved:
        return None
    where = os.path.join(cwd, moved) if moved else cwd
    if where == cwd:
        return ctx
    from .gitctx import GitError, resolve

    try:
        there = resolve(where)
    except (GitError, OSError):
        return None
    return there if there.repo_key == ctx.repo_key else None


def unplaceable(command: str) -> str:
    """The refusal for a merge that names no pull request, run where `merged_in` cannot place."""
    return (
        "claude-bestpractice: this merge names no pull request, and it runs after "
        f"`cd {_moved_to(command, 'merge')}`, which this gate cannot place in a working tree of "
        "this clone. `gh pr merge` with no number merges the pull request of the branch checked "
        "out where it runs, so which one this is, whether the founder's `+merge` covers it and "
        "what to check before it are all unknown here.\n"
        "Name the pull request, or write its tree's path out:\n"
        "  gh pr merge <number> --merge\n"
        "  cd <path of its tree> && gh pr merge --merge\n"
        f"{NO_MERGE_COMMIT}"
    )


def _branch_where(command: str, verb: str, cwd: str) -> str:
    """The branch checked out where this line runs `gh pr <verb>`. "" when that place cannot be
    named, rather than the branch of the one the line left.

    The branch the line switches to before it, where it does, in the place it runs: a hook
    reads the line before it runs, and `git checkout -b fix/timeout && … && gh pr create`
    opened the pull request of a branch git did not have yet, filed under the branch the
    session stood on (#295)."""
    switched = _switched_to(command, verb, cwd)
    if switched is not None:
        return switched
    return _branch_of(_where(command, verb, cwd) or "")


def _elsewhere_on_the_line(command: str, verb: str, cwd: str) -> bool:
    """Does this line run `gh pr <verb>` anywhere but on the branch the session stands on: after
    a `cd`, or after switching branches?"""
    return bool(_moved_to(command, verb)) or _switched_to(command, verb, cwd) is not None


# `git checkout` and `git switch` naming the branch they make or move to, by the flag before it.
_NEW_BRANCH_FLAGS = frozenset({"-b", "-B", "--orphan", "-c", "-C", "--create", "--force-create"})


def _switched_to(command: str, verb: str, cwd: str) -> str | None:
    """The branch this line switches to before `gh pr <verb>`, where that runs. None when it
    switches none there; "" when it switches to one this cannot name, as `git checkout -` or
    `git switch "$B"` do.

    A `cd` after the switch leaves the tree it was made in, so only a switch made where the
    call then runs counts.
    """
    from . import shellcmd

    moved = ""
    switched: str | None = None
    for argv in _read_in_order(command):
        if _is_the_call(argv, verb):
            return switched
        if argv[0] == "cd" and len(argv) > 1:
            moved = os.path.join(moved, os.path.expanduser(argv[1]))
            switched = None
        elif shellcmd.program_name(argv[0]) == "git" and argv[1:2] in (["checkout"], ["switch"]):
            switched = _switch_target(argv[2:], os.path.join(cwd, moved) if moved else cwd)
    return None


def _is_the_call(argv: list[str], verb: str) -> bool:
    """Is this command the `gh pr <verb>` a line is read up to? A merge only as `_merges` has it."""
    return (shellcmd.program_name(argv[0]) == "gh" and argv[1:3] == ["pr", verb]
            and (verb != "merge" or _merges(argv)))


def _switch_target(words: list[str], where: str) -> str | None:
    """The branch one `git checkout` or `git switch` moves to, given the words after the verb
    and the directory it runs in. None for a checkout of files; "" for a branch this cannot
    name."""
    made = _new_branch(words)
    if made is not None:
        return _nameable(made)
    if "--" in words:
        return None
    if {"--detach", "-d", "-"} & set(words):
        return ""
    plain = [word for word in words if not word.startswith("-")]
    if len(plain) != 1:
        return None
    if not _nameable(plain[0]):
        return ""
    return plain[0] if _is_branch(plain[0], where) else None


def _new_branch(words: list[str]) -> str | None:
    """The branch `-b`, `-c` or their kin make, `--create=<name>` included; "" where the flag
    has nothing after it, None where there is no such flag."""
    for index, word in enumerate(words):
        if word in _NEW_BRANCH_FLAGS:
            return words[index + 1] if index + 1 < len(words) else ""
        flag, given, value = word.partition("=")
        if given and flag in _NEW_BRANCH_FLAGS:
            return value
    return None


def _nameable(name: str) -> str:
    """`name`, or "" where only the shell can say what it is."""
    return "" if "$" in name or "`" in name else name


def _is_branch(name: str, where: str) -> bool:
    """Is `name` a branch of the repository at `where`, here or on a remote git checks it out
    from?"""
    from .gitctx import _status

    for ref in (f"refs/heads/{name}", f"refs/remotes/origin/{name}"):
        try:
            code, _ = _status(["rev-parse", "--verify", "--quiet", ref], where)
        except (OSError, ValueError):
            return False
        if code == 0:
            return True
    return False


def _where(command: str, verb: str, cwd: str) -> str | None:
    """The directory this line runs `gh pr <verb>` in: `cwd`, moved by each `cd` before it.
    None when a `cd` leads somewhere only the shell can name, as `cd $TREE` does.

    Relative to `cwd`, which is where the session stands. It was read from wherever the hook
    process happened to be started, so `cd ../b` named no tree, and the pull request opened in
    `b` went on record for the branch the session stood on: #813's number landed on #794's
    record, and #813 had none for the founder's word to name (#248).
    """
    moved = _moved_to(command, verb)
    if "$" in moved or "`" in moved:
        return None
    return os.path.join(cwd, moved) if moved else cwd


def _moved_to(command: str, verb: str) -> str:
    """Where the `cd`s this line runs before `gh pr <verb>` lead, joined in order. "" when
    none comes before it: a `cd` after it moves the shell once the call is already made."""
    moved = ""
    for argv in _read_in_order(command):
        if _is_the_call(argv, verb):
            return moved
        if argv[0] == "cd" and len(argv) > 1:
            moved = os.path.join(moved, os.path.expanduser(argv[1]))
    return ""


def _read_in_order(command: str) -> list[list[str]]:
    """The commands of a line in the order they move the shell: also behind `{`, `then`, `do`,
    which `shellcmd.commands` read as the program, so `if …; then cd T && gh pr create; fi` ran
    nowhere but where the session stood (card 0124). Empty for a line holding a subshell, a
    `case` or a function, where a `cd` may move nothing after it."""
    from . import shellcmd

    return shellcmd.commands_in_any_shape(command, groups=False)


def _branch_of(directory: str) -> str:
    """The branch checked out in `directory`. Empty when it is not a working tree."""
    if not directory:
        return ""
    from .gitctx import _run

    try:
        return _run(["rev-parse", "--abbrev-ref", "HEAD"], directory, check=False).strip()
    except (OSError, ValueError):
        return ""


# `owner/repo` out of either URL spelling git writes. Anything else — a local path, a
# host this does not recognise — leaves the set empty, and an empty set vouches for
# nothing, which is the safe direction.
_REMOTE = re.compile(
    r"^(?:[a-z][a-z0-9+.-]*://(?:[^/@]+@)?[^/:]+(?::\d+)?/|(?:[^/@:\\]+@)?[^/:\\]+:)"
    r"(?P<owner>[^/:]+)/(?P<repo>[^/]+?)(?:\.git)?/?$", re.I)


def _remote_names(ctx: GitContext) -> set[str]:
    from .gitctx import _run

    names: set[str] = set()
    try:
        listed = _run(["remote"], ctx.worktree_root, check=False).split()
    except (OSError, ValueError):
        return names
    for remote in listed[:8]:
        try:
            url = _run(["remote", "get-url", remote], ctx.worktree_root, check=False).strip()
        except (OSError, ValueError):
            continue
        found = _REMOTE.search(url)
        if found:
            names.add(f"{found['owner']}/{found['repo']}".lower())
    return names


# A pull request's address, which `gh` takes in place of its number, and names its repository:
# with whatever follows the number, as a link to its files, a comment or a commit carries it.
# Read only to the number, `…/pull/7/files` of another repository was this one's #7.
_PULL_URL = re.compile(
    r"https?://[^/\s]+/(?P<owner>[^/\s]+)/(?P<repo>[^/\s]+)/pull/\d+(?:[/?#]\S*)?")


def _as_repository(value: str) -> str:
    """`owner/name` out of `[HOST/]OWNER/REPO`, as `gh` takes a repository; "?" for a value
    that is not one, which no remote here matches."""
    parts = value.strip().strip("/").lower().split("/")
    return "/".join(parts[-2:]) if len(parts) >= 2 and all(parts[-2:]) else "?"


def _repo_option(words: list[str]) -> str:
    """The repository one `gh` call names with `--repo` or `-R`, the value apart, after `=` or
    joined to `-R`. "?" for a group of short flags holding `R`, whose value is not told apart
    here, and "" when none is given."""
    for index, word in enumerate(words):
        if word in ("--repo", "-R"):
            return _as_repository(words[index + 1] if index + 1 < len(words) else "")
        if word.startswith("--repo="):
            return _as_repository(word.split("=", 1)[1])
        if word.startswith("-R"):
            return _as_repository(word[2:].lstrip("="))
        if word.startswith("-") and not word.startswith("--") and "R" in word:
            return "?"
    return ""


def _gh_repo(line: str) -> str:
    """The `GH_REPO` a `gh` on this line runs with: set on the line, or else in the environment
    this hook was started with, which the session's shell inherits too. "" for none."""
    from . import shellcmd

    for argv in shellcmd.segments(line):
        for word in argv:
            if word.startswith("GH_REPO="):
                value = word.split("=", 1)[1]
                return _as_repository(value) if value else ""
    value = os.environ.get("GH_REPO", "")
    return _as_repository(value) if value.strip() else ""


def _repositories_in(argv: list[str], line: str) -> set[str]:
    """Every repository one `gh` call names outright: its `--repo`, the owner and name in a pull
    request's URL among its words, and else the `GH_REPO` it runs with, which those override."""
    named = {_repo_option(argv[1:])} - {""}
    named |= {f"{found['owner']}/{found['repo']}".lower()
              for found in map(_PULL_URL.fullmatch, argv) if found}
    return named or ({_gh_repo(line)} - {""})


def _repositories_named(tool_name: str, tool_input: dict[str, Any], command: str) -> set[str]:
    """The repositories this call names outright; empty when it names none.

    Read off `gh` calls only: `grep -R pattern` named a repository called `pattern`, and every
    line holding one asked git for this clone's remotes."""
    if any(tool.search(tool_name) for tool in
           (_OPENS_TOOL, _MERGES_TOOL, _CLOSES_TOOL, _READS_TOOL)):
        owner = str(tool_input.get("owner") or "").strip()
        repo = str(tool_input.get("repo") or "").strip()
        return {f"{owner}/{repo}".lower()} if owner and repo else set()
    if "gh" not in command:
        return set()
    from . import shellcmd

    named: set[str] = set()
    for argv in shellcmd.commands(command):
        if shellcmd.program_name(argv[0]) == "gh":
            named |= _repositories_in(argv, command)
    return named


def about_this_repository(ctx: GitContext, tool_name: str, tool_input: dict[str, Any],
                          command: str = "") -> bool:
    """Is this pull request call about the repository the session is standing in?

    The obligation is recorded either way — a session that opened a pull request somewhere
    else still opened one, and the board should say so. What this decides is narrower and
    is only ever asked at the vouch: sparing the founder a prompt on a call that names
    somebody else's repository is outside every boundary this plugin publishes.

    Naming nothing is this repository, because that is what `gh` resolves a bare call to —
    the remote of the tree it is run in.
    """
    named = _repositories_named(tool_name, tool_input, command)
    return not named or named <= _remote_names(ctx)


def elsewhere(ctx: GitContext, tool_name: str, tool_input: dict[str, Any],
              command: str = "") -> bool:
    """Does this call name a repository this clone's remotes say is not this one?

    Asked before a merge is matched to this clone's records by its number. False where the call
    names none, and where no remote of this clone names one: a clone whose remotes say nothing
    cannot tell its own pull requests from another repository's, and is matched as it was.
    """
    named = _repositories_named(tool_name, tool_input, command)
    if not named:
        return False
    here = _remote_names(ctx)
    return bool(here) and not named <= here


def about_current_branch(tool_name: str, command: str) -> bool:
    """Does this merge unambiguously concern the branch that is checked out?

    `gh pr merge` with no number merges whatever pull request belongs to the current
    branch — so the checks below are about exactly the thing being merged, whether or not
    this plugin was installed when the pull request was opened. A numbered call is a
    different matter and is judged only against a recorded obligation.
    """
    if _MERGES_TOOL.search(tool_name):
        return False
    found = _merge_call(command)
    return bool(found is not None and not _number(found))


# How a merge is covered by the founder's word: as one of the pull requests a `+merge`
# named, or by the single merge a `+merge` allows when it named none.
POOLED, ONCE = "pooled", "once"


def _entry(record: dict[str, Any]) -> str:
    """One pull request, as a `+merge` names it: its branch and the moment it was opened.

    The moment as well as the branch, because a branch carries on after its pull request is
    merged and gets a NEW one — which nobody has looked at, and no earlier word covers.
    """
    return f"{record.get('branch')}@{float(record.get('opened_at') or 0):.3f}"


def _pool(ctx: GitContext) -> list[str]:
    return (config.asked_for(ctx, config.MERGE_POOL) or "").split()


def _the_chats(ctx: GitContext, session_id: str) -> Callable[[Any], bool]:
    """Whether a record's session is the chat this session is: the one the founder spoke in.

    The chat, not the process. A pull request records the identity that opened it, and
    `sessions.identities` unites identities only while they are one running process. A chat
    restarted with `--resume` is a new process with the same harness id, so everything it
    opened before the restart stopped being its own: `+merge` named only what it had opened
    since, took the one-merge word with it, and a merge of #804 was refused as unaccepted
    after every `+merge` the founder sent (#241). A `claude -p` it started carries that
    harness id too, and the founder speaks to one only through the chat that started it.
    """
    from . import hookio, sessions

    mine = sessions.identities(ctx, session_id)
    harness = hookio.harness_of(session_id, str(ctx.worktree_root))
    return lambda owner: owner in mine or hookio.composed_from(str(owner or ""), harness)


def accept_merges(ctx: GitContext, approvals: dict[str, str],
                  session_id: str, at: float | None = None) -> dict[str, str]:
    """The founder's word as it is recorded: a `+merge` names the pull requests it accepts.

    One `+merge` allowed one merge, so a session that had finished ten pull requests got
    the founder to say it ten times, in ten messages, about work they had already looked
    at together. Now it accepts every pull request the chat it was said to has open at
    that moment, each once.

    That chat's, not the clone's. The word is typed into one chat about the work in it;
    read across every session it would merge a sibling's pull request the founder had
    told that sibling to leave alone, which is #192 again with ten times the reach. And
    with none open it is what it always was — the one merge of the work just accepted,
    which the session opens, checks and merges by itself (decision 0010).

    Pull requests named by an earlier word and still open stay named. A draft is not named:
    it is work the founder paused, and a word about the finished ones is not a word about it.

    A pull request whose findings were put to the founder before this word has them taken off
    its list. So does one put to them in this chat that the word does not name: a merge of a
    pull request the chat did not open is refused where the founder reads it, and the word they
    answer with is the one merge it allows (#268).

    `at` is when the word was said, for one read back from the transcript after the fact
    (`founder.catch_up`): it names what was open then, never a pull request opened since,
    and decides only a finish that had been put to them by then. Now, when it is not given.
    """
    if config.APPROVE_MERGE not in approvals:
        return approvals
    said = time.time() if at is None else at
    still_open = {_entry(record): record for record in outstanding(ctx)}
    ours = _the_chats(ctx, session_id)
    named = _open_when_said(ours, still_open, said)
    shown_here = {entry for entry, record in still_open.items() if ours(record.get(SHOWN_TO))}
    for entry in sorted(named | shown_here):
        _accept_its_findings(ctx, str(still_open[entry].get("branch") or ""), said)
    named |= _shown_before(ctx, session_id, said, still_open)
    _note_the_commits(ctx, named, still_open)
    if not named:
        return approvals
    settled = _settled_numbers(ctx)
    kept = {entry for entry in _pool(ctx) if _may_still_merge(entry, still_open, settled)}
    rest = {key: value for key, value in approvals.items() if key != config.APPROVE_MERGE}
    return {**rest, config.MERGE_POOL: " ".join(sorted(kept | named))}


def take_merged_off_the_pool(ctx: GitContext) -> int:
    """Take off the pool every entry naming a pull request recorded merged, by its
    `branch@opened_at` or its `#<n>`: it can never merge again, and a refusal listing it said the
    word still named it (#293). A closed one stays, carried to the pull request its branch opens
    next (`_carried`, #279), as do a number not on record and another repository's. How many went."""
    rows = [row for row in store.read_jsonl(store.tier_b(ctx, PR_FILE))
            if isinstance(row, dict) and row.get("branch") and row.get("state") == MERGED]
    merged = {_entry(row) for row in rows} | {f"#{number}" for number in
                                              (_as_number(row.get("number")) for row in rows) if number}
    gone = set(_pool(ctx)) & merged
    if gone:
        config.drop_tokens(ctx, config.MERGE_POOL, gone)
    return len(gone)


def _note_the_commits(ctx: GitContext, named: set[str],
                      still_open: dict[str, dict[str, Any]]) -> None:
    """Record, on each pull request the founder's word names, the commit its branch is at as
    the one the word was said about (`MERGE_ACCEPTED_ON`), and its diff there
    (`MERGE_ACCEPTED_PATCH`). Read back from the record as it is now, so what the word decided
    on it a moment ago stays."""
    from . import mergecheck

    for entry in sorted(named & still_open.keys()):
        branch = str(still_open[entry].get("branch") or "")
        head = _tip(ctx, branch)
        latest = _records(ctx).get(branch) or {}
        if not head or _entry(latest) != entry:
            continue
        patch = mergecheck.patch_of(ctx, latest, head)
        if (latest.get(MERGE_ACCEPTED_ON), latest.get(MERGE_ACCEPTED_PATCH)) != (head, patch):
            _write(ctx, {**latest, MERGE_ACCEPTED_ON: head, MERGE_ACCEPTED_PATCH: patch})


def stamp_the_accepted_diffs(ctx: GitContext) -> str:
    """Repair: give each open record that names the commit a `+merge` was said about the diff
    it had there, as `mergecheck.patch_of` reads it now. How many were stamped, "" for none.

    Written before the word kept its diff, such a record would otherwise be judged with no diff
    to compare (`mergecheck._since_the_word` then asks nothing), and a code change pushed after
    the word would merge on it. One stamped while the id was read with three lines of context
    holds another algorithm's id, and the next rebase would put the merge to the founder again.
    A commit this clone no longer has stamps nothing.
    """
    from . import mergecheck

    stamped = 0
    for record in outstanding(ctx):
        head = str(record.get(MERGE_ACCEPTED_ON) or "")
        patch = mergecheck.patch_of(ctx, record, head) if head else ""
        if patch and patch != record.get(MERGE_ACCEPTED_PATCH):
            _write(ctx, {**record, MERGE_ACCEPTED_PATCH: patch})
            stamped += 1
    return str(stamped) if stamped else ""


# The pull requests a chat put in front of the founder by number in the turn before they spoke:
# looked at one by one, or refused a merge of. A session asked to close every hanging pull
# request checked #936, #941 and #967, listed them, and was answered `+merge`; with none of its
# own open the word was the one merge it always was, and #941 was refused next (#276). #967,
# another chat's, was refused after every `+merge` in the chat that had shown it (#272).
SHOWN = "pull-requests-shown.json"
# How many of a chat's messages are kept, and what was shown since the oldest of them.
_PROMPTS_KEPT = 4


# The `gh pr` verbs that show one pull request, with the flags of theirs that take a value
# (gh 2.89, cli.github.com/manual).
_SHOWING_VERBS = ("view", "checks", "diff")
_SHOWING_VALUE_FLAGS = frozenset({"--json", "-q", "--jq", "-t", "--template", "-i",
                                  "--interval", "--color", "-R", "--repo"})


def reads_one(tool_name: str) -> bool:
    """Is this the GitHub tool reading one pull request?"""
    return bool(_READS_TOOL.search(tool_name))


def numbers_shown(ctx: GitContext, tool_name: str, command: str, tool_input: dict[str, Any],
                  cwd: str) -> list[int]:
    """The pull requests of this repository a call puts in front of the founder by number:
    `gh pr view|checks|diff <n>`, or the GitHub tool reading one. A listing shows none, and
    neither does a call about another repository, named outright or by where it runs."""
    return [key for key in _keys_shown(ctx, tool_name, command, tool_input, cwd)
            if isinstance(key, int)]


def note_shown(ctx: GitContext, session_id: str, tool_name: str, command: str,
               tool_input: dict[str, Any], cwd: str) -> None:
    """Note the pull requests a call puts in front of the founder: this repository's by number,
    and another repository's as `owner/repo#<n>`, which a merge of it there is matched by
    (card 0207)."""
    shown(ctx, session_id, _keys_shown(ctx, tool_name, command, tool_input, cwd))


def _keys_shown(ctx: GitContext, tool_name: str, command: str,
                tool_input: dict[str, Any], cwd: str) -> list[int | str]:
    """What `note_shown` notes: this repository's numbers, another's `owner/repo#<n>`."""
    if _READS_TOOL.search(tool_name):
        number = _as_number(tool_input.get("pullNumber"))
        if number <= 0:
            return []
        if about_this_repository(ctx, tool_name, tool_input):
            return [number]
        return _keyed(_not_here(ctx, _repositories_named(tool_name, tool_input, "")), [number])
    if tool_name != "Bash" or "gh" not in command:
        return []
    return _shown_on_the_line(ctx, command, cwd)


def _keyed(repositories: set[str], numbers: list[int]) -> list[str]:
    """Another repository's pull requests as the founder's word keeps them: `owner/repo#<n>`.
    Their numbers are their own, and this clone's `#<n>` is a different pull request."""
    return [f"{repository}#{number}" for repository in sorted(repositories) for number in numbers]


# A pull request of another repository, as `_keyed` writes it.
_FOREIGN = re.compile(r"[\w.-]+/[\w.-]+#\d+")


def _not_here(ctx: GitContext, repositories: set[str]) -> set[str]:
    """Those of `repositories` this clone's remotes say are not this one. None where its remotes
    name nothing: such a clone cannot tell its own pull requests from another's."""
    here = _remote_names(ctx) if repositories else set()
    return repositories - here if here else set()


def _repositories_elsewhere(ctx: GitContext, argv: list[str], command: str, moved: str,
                            cwd: str) -> set[str]:
    """The other repository one `gh` call is about: named outright and not this clone's, or
    else named by none and run in another clone, `cwd` moved by `moved`, by that clone's
    remotes. Empty for this repository, and where this cannot tell."""
    named = _repositories_in(argv, command)
    if named:
        return _not_here(ctx, named)
    if not moved or "$" in moved or "`" in moved:
        return set()
    from .gitctx import GitError, resolve

    try:
        there = resolve(os.path.join(cwd, moved))
    except (GitError, OSError):
        return set()
    if there.repo_key == ctx.repo_key:
        return set()
    theirs = _remote_names(there)
    # A clone of this repository too has this repository's numbers.
    return _not_here(ctx, theirs) if theirs and not theirs & _remote_names(ctx) else set()


def merged_elsewhere(ctx: GitContext, tool_name: str, tool_input: dict[str, Any], command: str,
                     cwd: str, number: int) -> list[str]:
    """The pull request of another repository a merge of `number` is, as `owner/repo#<n>`;
    empty for this repository's. Named by `-R`, a URL, `GH_REPO` or the tool's owner and
    repo, or merged after a `cd` into another clone.

    `cd <its clone> && gh pr merge 48` was matched to this clone's #48: judged by its blockers,
    covered by the word naming it, and settled as merged (card 0207)."""
    if number <= 0:
        return []
    if tool_name != "Bash":
        return _keyed(_not_here(ctx, _repositories_named(tool_name, tool_input, command)),
                      [number])
    from . import shellcmd

    moved = _moved_to(command, "merge")
    found: set[str] = set()
    for argv in shellcmd.runs(command, "gh", "pr", "merge"):
        found |= _repositories_elsewhere(ctx, argv, command, moved, cwd)
    return _keyed(found, [number])


def _shown_on_the_line(ctx: GitContext, command: str, cwd: str) -> list[int | str]:
    """The pull requests a shell line shows by number, each `gh pr view|checks|diff` placed
    where the `cd`s before it leave it: this repository's by number, another's keyed."""
    from . import shellcmd

    found: list[int | str] = []
    moved = ""
    for argv in shellcmd.commands(command):
        if argv[0] == "cd" and len(argv) > 1:
            moved = os.path.join(moved, os.path.expanduser(argv[1]))
        elif _shows(argv):
            numbers = _shown_by(shellcmd.without_redirections(argv[3:]))
            if numbers and _about_here(ctx, argv, command, moved, cwd):
                found += numbers
            elif numbers:
                found += _keyed(_repositories_elsewhere(ctx, argv, command, moved, cwd), numbers)
    return found


def _shows(argv: list[str]) -> bool:
    """Is this command a `gh pr view|checks|diff`?"""
    return shellcmd.program_name(argv[0]) == "gh" and argv[1:2] == ["pr"] \
        and argv[2:3] != [] and argv[2] in _SHOWING_VERBS


def _shown_by(words: list[str]) -> list[int]:
    """The pull request numbers among one `gh pr view|checks|diff`'s words."""
    shown_here: list[int] = []
    taken = False
    for word in words:
        if taken:
            taken = False
        elif word in _SHOWING_VALUE_FLAGS:
            taken = True
        elif not word.startswith("-"):
            shown_here.append(int(word) if word.isdigit() else number_in(word))
    return [number for number in shown_here if number > 0]


def _about_here(ctx: GitContext, argv: list[str], command: str, moved: str, cwd: str) -> bool:
    """Is this `gh` call about this clone's repository: naming it, or naming none and run in one
    of its trees, `cwd` moved by `moved`? `gh` resolves a call that names none to the remote of
    where it runs."""
    named = _repositories_in(argv, command)
    if named:
        return named <= _remote_names(ctx)
    return _tree_at(ctx, moved, cwd) is not None


# A pull request of this repository the session's message to the founder names: by a link to it,
# or as `#<n>` (`owner/repo#<n>`) where a pull request on record here, open, carries the number.
# A bare number is as often an issue, and a word naming only an issue would have taken away the
# one merge a word allows when it names nothing.
_LINKED = re.compile(
    r"https?://[^/\s]+/(?P<owner>[^/\s]+)/(?P<repo>[^/\s]+)/pull/(?P<number>\d+)\b")
_HASHED = re.compile(r"(?<![\d/#&])(?:(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+))?#(?P<number>\d+)\b")


def named_in_message(ctx: GitContext, text: str) -> list[int]:
    """The pull requests of this repository a message the session wrote to the founder names by
    number, which their answer to it is about.

    The session opened #1139 and #1140, named both by number and link in its message, and was
    answered `+merge`. The word counted what a `gh pr view` had put in front of them and not
    what the message they answered had: #1139 merged, #1140 was refused, and the refusal itself
    had said the word covers "every one you showed them by number" (#295).
    """
    if "#" not in text and "/pull/" not in text:
        return []
    here = _remote_names(ctx)
    found = {int(match["number"]) for match in _LINKED.finditer(text)
             if f"{match['owner']}/{match['repo']}".lower() in here}
    # One whose branch went from this clone is still one GitHub may have open (#325).
    recorded = _unsettled_numbers(ctx)
    for match in _HASHED.finditer(text):
        named = f"{match['owner']}/{match['repo']}".lower() if match["owner"] else ""
        if int(match["number"]) in recorded and (not named or named in here):
            found.add(int(match["number"]))
    return sorted(found)


def note_named(ctx: GitContext, session_id: str, text: str) -> None:
    """Note the pull requests a message to the founder names, which their answer is about: this
    repository's as `named_in_message` reads them, and another's by a link to it, as
    `owner/repo#<n>`. Not by `owner/repo#<n>` in prose: nothing here records that repository's
    pull requests, and an issue named so would take away the one merge (card 0207)."""
    shown(ctx, session_id, [*named_in_message(ctx, text), *_linked_elsewhere(ctx, text)],
          named=True)


def _linked_elsewhere(ctx: GitContext, text: str) -> list[str]:
    """Another repository's pull requests a text links to, keyed as `_keyed` does."""
    if "/pull/" not in text:
        return []
    linked: dict[str, set[str]] = {}
    for match in _LINKED.finditer(text):
        linked.setdefault(f"{match['owner']}/{match['repo']}".lower(), set()).add(match["number"])
    elsewhere = _not_here(ctx, set(linked))
    return sorted(f"{repository}#{number}" for repository in elsewhere
                  for number in linked[repository])


def put_to_the_founder(ctx: GitContext, session_id: str, tool_name: str, command: str,
                       tool_input: dict[str, Any], cwd: str, number: int) -> None:
    """Note that a merge of `number` was refused where the founder reads it, so that the word
    they answer with names it. Another repository's by `owner/repo#<n>`: its numbers are its
    own (card 0207)."""
    if number <= 0:
        return
    if tool_name == "Bash":
        from . import shellcmd

        ours = any(_about_here(ctx, argv, command, _moved_to(command, "merge"), cwd)
                   for argv in shellcmd.runs(command, "gh", "pr", "merge"))
    else:
        ours = about_this_repository(ctx, tool_name, tool_input)
    shown(ctx, session_id, [number] if ours else
          merged_elsewhere(ctx, tool_name, tool_input, command, cwd, number))


def prompted(ctx: GitContext, session_id: str, *moments: float) -> None:
    """Note that the founder wrote to this chat at these moments: what it shows after is shown
    to them. A message sent into a running turn, which no hook hears, is one as well."""
    if not moments:
        return

    def note(chat: dict[str, Any]) -> None:
        kept = {float(when) for when in chat.get("prompts", [])} | set(moments)
        chat["prompts"] = sorted(kept)[-_PROMPTS_KEPT:]
        oldest = chat["prompts"][0]
        for kept_as in ("numbers", "named"):
            chat[kept_as] = {key: when for key, when in chat.get(kept_as, {}).items()
                             if when >= oldest}
    _rewrite_shown(ctx, session_id, note)


def shown(ctx: GitContext, session_id: str, numbers: Sequence[int | str],
          named: bool = False) -> None:
    """Note that this chat showed the founder these pull requests, by number, now: another
    repository's as `owner/repo#<n>`.

    `named` for the ones its message to them names. A draft among those is named by the word
    that answers the message (decision 0086); one only looked at is not (decision 0043).
    """
    wanted = [number for number in numbers if isinstance(number, str) or number > 0]
    if not wanted:
        return
    now = time.time()

    def note(chat: dict[str, Any]) -> None:
        for kept_as in ("numbers", "named") if named else ("numbers",):
            chat.setdefault(kept_as, {}).update({str(number): now for number in wanted})
    _rewrite_shown(ctx, session_id, note)


def _rewrite_shown(ctx: GitContext, session_id: str,
                   change: Callable[[dict[str, Any]], None]) -> None:
    path = store.tier_b(ctx, SHOWN)
    with store.file_lock(store.tier_b(ctx, SHOWN + ".lock")):
        found = store.read_json(path, default={})
        every = found if isinstance(found, dict) else {}
        key = _chat_key(ctx, session_id)
        chat = every.get(key) if isinstance(every.get(key), dict) else {}
        change(chat)
        every[key] = chat
        store.write_json(path, every)


def _chat_key(ctx: GitContext, session_id: str) -> str:
    """Whose notes these are: the chat by its harness id, or the identity itself where it has
    none to give. Every anonymous session shared the one unnamed chat's notes."""
    from . import founder

    return founder.chat_of(ctx, session_id)


def _chat(ctx: GitContext, session_id: str) -> dict[str, Any]:
    """This chat's notes: what it showed the founder, and what their word was used on."""
    found = store.read_json(store.tier_b(ctx, SHOWN), default={})
    chat = found.get(_chat_key(ctx, session_id)) if isinstance(found, dict) else None
    return chat if isinstance(chat, dict) else {}


# How many of a chat's merges on the founder's word its notes keep: what a refusal names.
_USED_KEPT = 8


def _note_used(ctx: GitContext, session_id: str, merge: dict[str, Any]) -> None:
    """Note, in the chat that made it, a merge the founder's word was used on, by the name a
    refusal gives it. Nothing kept it: once the word ran out, the refusal named the pool other
    chats' words had left, and said it was said to them (#293)."""
    named = merge.get("named") if isinstance(merge.get("named"), dict) else {}
    number = _as_number(merge.get("number")) or _as_number(named.get("number"))
    called = f"#{number}" if number else \
        str(named.get("branch") or next(iter(merge.get("foreign") or []), ""))
    if not called:
        return
    now = time.time()

    def note(chat: dict[str, Any]) -> None:
        chat["used"] = [*(chat.get("used") or [])[1 - _USED_KEPT:], [called, now]]
    _rewrite_shown(ctx, session_id, note)


def _used_since(ctx: GitContext, session_id: str, said: float) -> list[str]:
    """The merges this chat's word, said at `said`, was used on, oldest first."""
    from .delivery import stamp

    rows = (_chat(ctx, session_id).get("used") or []) if said else []
    return [str(row[0]) for row in rows
            if isinstance(row, list) and len(row) == 2 and stamp(row[1]) >= said]


def _shown_before(ctx: GitContext, session_id: str, said: float,
                  still_open: dict[str, dict[str, Any]]) -> set[str]:
    """What this chat showed the founder between their previous message and the word, as the
    pool names it: a recorded pull request by its entry, and any other by `#<number>`. Not one
    recorded here as merged or closed: a word naming only what cannot merge would have taken
    away the one merge it allows. Not a draft either, unless the message they answered named
    it: paused work was put to them by number, and their word is about it (decision 0086)."""
    chat = _chat(ctx, session_id)
    if not chat:
        return set()
    # The word's own message is noted after it is heard, so the latest before it is the last one.
    since = max((when for when in chat.get("prompts", []) if when < said), default=0.0)
    numbers, named = ({int(key) for key, when in chat.get(kept_as, {}).items()
                       if since < when <= said and str(key).isdigit()}
                      for kept_as in ("numbers", "named"))
    by_number = {_as_number(record.get("number")): entry for entry, record in still_open.items()}
    drafts = {_as_number(record.get("number")) for record in still_open.values()
              if record.get("draft")}
    return {by_number.get(number, f"#{number}")
            for number in (numbers - drafts | named) - _settled_numbers(ctx)} \
        | _shown_elsewhere(chat, since, said)


def _shown_elsewhere(chat: dict[str, Any], since: float, said: float) -> set[str]:
    """Another repository's pull requests a chat showed between `since` and `said`, as
    `owner/repo#<n>`. Whether one is a draft is not known here."""
    return {str(key) for kept_as in ("numbers", "named")
            for key, when in chat.get(kept_as, {}).items()
            if since < when <= said and _FOREIGN.fullmatch(str(key))}


def _settled_numbers(ctx: GitContext) -> set[int]:
    """The pull requests recorded here as merged or closed, by number. Not one that left the
    board because its branch went from this clone: GitHub may still have it open (#325)."""
    return {_as_number(row.get("number")) for row in _records(ctx).values()
            if row.get("state") != OPEN and row.get(SETTLED_BY) != GONE} - {0}


def _unsettled_numbers(ctx: GitContext) -> set[int]:
    """The pull requests on record here that may still merge, by number: open, or gone from
    this clone with nothing to say GitHub closed them."""
    gone = {_as_number(row.get("number")) for row in _records(ctx).values()
            if row.get("state") != OPEN and row.get(SETTLED_BY) == GONE}
    return ({_as_number(row.get("number")) for row in outstanding(ctx)} | gone) - {0}


def _may_still_merge(entry: str, still_open: dict[str, dict[str, Any]],
                     settled: set[int]) -> bool:
    """Does an entry of the pool name a pull request that can still merge: one recorded open,
    a number nothing here records as merged or closed, or another repository's, of which
    nothing here records any?"""
    if entry in still_open or _FOREIGN.fullmatch(entry):
        return True
    return entry.startswith("#") and entry[1:].isdigit() and int(entry[1:]) not in settled


def _open_when_said(ours: Callable[[Any], bool], still_open: dict[str, dict[str, Any]],
                    said: float) -> set[str]:
    """The chat's finished pull requests, of those still open, that were open at `said`."""
    return {entry for entry, record in still_open.items()
            if ours(record.get("session_id")) and not record.get("draft")
            and float(record.get("opened_at") or 0) <= said}


def named_by(ctx: GitContext, number: int, current: bool = False) -> dict[str, Any] | None:
    """The open pull request a merge names, whichever branch it is on. None when unknown.

    Not `gated_by`: that one answers "is this merge about the branch checked out here?",
    and a numbered merge of another branch is not. This answers "which pull request is
    it?", which is what a `+merge` that named several has to be asked.
    """
    record = _record_of(ctx, ctx.branch) if current or not number \
        else _records(ctx).get(_numbered(ctx, number))
    return record if record and record.get("state") == OPEN else None


def unplaced(ctx: GitContext, number: int, session_id: str) -> str:
    """The refusal for a merge by a number no record carries, when the word may cover it.
    "" when it does not apply.

    A `+merge` names the chat's open pull requests by their records, and a merge that gives
    a number is matched to a record by the number it learned. One opened with `gh pr create`
    before that number was read off its output never learned it, so `gh pr merge 48`
    matched nothing and was told no `+merge` was on record, while one was, for that very
    pull request. The session asked the founder for the word four times (#241). This says
    what is true, and names the merge that matches by branch instead.
    """
    if number <= 0 or _numbered(ctx, number):
        return ""
    ours = _the_chats(ctx, session_id)
    pooled = set(_pool(ctx))
    blind = sorted({str(record.get("branch")) for record in outstanding(ctx)
                    if ours(record.get("session_id")) and _entry(record) in pooled
                    and not _as_number(record.get("number"))})
    if not blind:
        return ""
    return (
        f"claude-bestpractice: #{number} is not a pull request this clone knows by number. The "
        f"founder's `+merge` is on record for this chat's pull request on {', '.join(blind[:3])}, "
        "and that one's number was never learned here.\n"
        f"If #{number} is it, merge it without the number, from the tree that has its branch "
        "checked out, where it is matched by the branch:\n"
        "  gh pr merge --merge\n"
        f"{NO_MERGE_COMMIT}\n"
        "Do not ask the founder for `+merge` again: their word is already on record."
    )


def uncovered(ctx: GitContext, record: dict[str, Any] | None, number: int,
              session_id: str, foreign: list[str] | None = None) -> str:
    """What the founder's word on record names, and why this merge is not among it. "" when no
    word naming pull requests is on record.

    The refusal said "no `+merge` from the founder is on record" for any merge the word did not
    cover, beside a word naming three other pull requests. #967 was refused that way after
    every `+merge` sent, and nothing said what the word did name, or why #967 was not in it
    (#272).

    Once the word said in this chat has been used, that is what it says first: what it was used
    on, and what of this chat's it still names. The pool alone is the clone's, so a stack merged
    on one word was refused naming what other chats' words had left there, as said to them (#293).

    `foreign`, another repository's pull request as `owner/repo#<n>`, is named alone: this
    clone's pull requests say nothing of it, and were listed in its place (card 0207).
    """
    from . import founder

    if foreign:
        return (f"the founder's `+merge` on record does not name {', '.join(foreign)}."
                if _pool(ctx) else "")
    said = founder.last_said(ctx, session_id, config.APPROVE_MERGE)
    used = _used_since(ctx, session_id, said)
    open_now = {_entry(row): row for row in outstanding(ctx)}
    why = _why_not_named(ctx, record, number, session_id, said)
    if used:
        ours = _the_chats(ctx, session_id)
        left = [_called(row, entry) for entry, row in open_now.items()
                if entry in _pool(ctx) and ours(row.get("session_id"))]
        still = f", and still names {_listed(left)}" if left else ""
        return (f"the founder's `+merge` in this chat was used on {_listed(used)}{still}, and not "
                f"this merge{why}.")
    pooled = _pool(ctx)
    if not pooled:
        return ""
    names = [_called(open_now.get(entry), entry) for entry in pooled]
    return f"the founder's `+merge` on record names {_listed(names)}, and not this merge{why}."


def _listed(names: list[str]) -> str:
    """Pull requests as a refusal lists them: four, then how many more."""
    return ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")


def _called(record: dict[str, Any] | None, entry: str) -> str:
    """A pull request the word names, by number where this clone learned it."""
    number = _as_number((record or {}).get("number"))
    return f"#{number}" if number else entry.rsplit("@", 1)[0]


def _why_not_named(ctx: GitContext, record: dict[str, Any] | None, number: int,
                   session_id: str, said: float = 0.0) -> str:
    """Why a `+merge` naming a chat's open pull requests did not name this one, as `: why`, or
    "" where the records do not say.

    Only what the records hold. Which of its merges were used, and when a word was said, they
    did not, and a reason guessed from neither was the false one (#272). `said` is when the word
    was last said in this chat, as the log of words heard has it, 0.0 where it never was here.
    """
    if record is None:
        return _not_open(ctx, number)
    if record.get("draft"):
        return ": it is recorded as a draft, and a `+merge` names no paused work"
    from . import sessions

    ours = _the_chats(ctx, session_id)
    opener = str(record.get("session_id") or "")
    if not ours(opener):
        return (f": it was opened by {sessions.called(ctx, opener)}, not this chat"
                if opener else ": it was found on GitHub, opened by no session here")
    return _why_not_this_chats(ctx, record, ours, said)


def _why_not_this_chats(ctx: GitContext, record: dict[str, Any], ours: Callable[[Any], bool],
                        said: float) -> str:
    """Why the word did not name a pull request this chat opened, as `: why`, or "".

    A word said in another chat is the reason only where none was said in this one: here, the
    word to explain is this chat's own (#293).
    """
    from .delivery import stamp

    branch = str(record.get("branch") or "")
    if any(entry.rsplit("@", 1)[0] == branch and entry != _entry(record) for entry in _pool(ctx)):
        return (f": it names the pull request {branch} had before this one, and carries to one "
                "opened since only where the branch is still at the commit they said it about")
    if said and stamp(record.get("opened_at")) > said:
        return ": this one was opened after they said it"
    elsewhere = "" if said else _said_elsewhere(ctx, ours)
    return (f": it was said to {elsewhere}, about the pull requests open there, not to this chat"
            if elsewhere else "")


def _said_elsewhere(ctx: GitContext, ours: Callable[[Any], bool]) -> str:
    """The chats the word on record was said to, by name, where this chat is not one of them.
    "" where it is, or the records do not say.

    Read off the pull requests the word names: it names only those of the chat it was said
    to, and the pool it is kept in is the clone's."""
    from . import sessions

    pooled = set(_pool(ctx))
    speakers = {str(row["session_id"]) for row in _records(ctx).values()
                if _entry(row) in pooled and row.get("session_id")}
    if not speakers or any(ours(speaker) for speaker in speakers):
        return ""
    return ", ".join(sessions.called(ctx, speaker) for speaker in sorted(speakers))


def _not_open(ctx: GitContext, number: int) -> str:
    """Why no open pull request on record is the one a merge names, as `: why`."""
    settled = next((row for row in _records(ctx).values()
                    if number and _as_number(row.get("number")) == number), None)
    if settled is None:
        return ": no open pull request on record here is this one"
    if settled.get(SETTLED_BY) == GONE:
        # Its branch went from this clone, which says nothing of GitHub, and the word that
        # answers this refusal names it (#325).
        return (f": #{number} left the board here when {local_branch(settled)} went from this "
                "clone, and no word since named it")
    return (f": #{number} is recorded here as {settled.get('state')} on "
            f"{settled.get('branch')}, so nothing open carried it")


def acceptance(ctx: GitContext, record: dict[str, Any] | None, number: int = 0,
               foreign: list[str] | None = None, *, session_id: str = "") -> str:
    """How the founder's word covers merging `record`, pull request `number`: `POOLED`, `ONCE`,
    or "" when it does not. A pull request shown to them by number and known here by nothing
    else is pooled as `#<number>`, and another repository's, `foreign`, as `owner/repo#<n>`.

    `ONCE` only for the chat of `session_id`, which holds a `+merge` that named nothing, and only
    for a pull request that chat opened or no session here did: never another chat's (decision
    0201). Asked for no chat, it never answers `ONCE`."""
    pooled = _pool(ctx)
    if (record is not None and _entry(record) in pooled) or (number > 0 and f"#{number}" in pooled) \
            or any(key in pooled for key in foreign or []):
        return POOLED
    return ONCE if _the_one_merge(ctx, record, session_id) else ""


def _the_one_merge(ctx: GitContext, record: dict[str, Any] | None, session_id: str) -> bool:
    """Does the one merge `session_id`'s chat holds cover `record`: one that chat opened, or one
    no session here opened? Never for no chat, never another chat's (decision 0201)."""
    if not session_id or not config.holds_word(ctx, config.APPROVE_MERGE,
                                               _chat_key(ctx, session_id)):
        return False
    opener = (record or {}).get("session_id")
    return not opener or _the_chats(ctx, session_id)(opener)


def spend(ctx: GitContext, record: dict[str, Any] | None, cover: str, number: int = 0,
          foreign: list[str] | None = None, session_id: str = "") -> None:
    """Take this merge off what the founder's word covers. Each pull request merges once:
    another repository's by its `owner/repo#<n>`, `foreign`. The one merge is `session_id`'s
    chat's, and other chats' stand."""
    if cover == ONCE:
        config.spend_word(ctx, config.APPROVE_MERGE, _chat_key(ctx, session_id))
        return
    if cover != POOLED or (record is None and number <= 0 and not foreign):
        return
    spent = {f"#{number}", *(foreign or [])} | ({_entry(record)} if record is not None else set())
    left = [entry for entry in _pool(ctx) if entry not in spent]
    if left:
        config.record_switches(ctx, {config.MERGE_POOL: " ".join(left)})
    else:
        config.clear_switch(ctx, config.MERGE_POOL)


# A merge this gate allowed, waiting on the result that only PostToolUse sees. Spent, settled
# and delivered before the call, a merge that then failed — a conflict, a branch behind its
# base, a check GitHub still waited on — had already taken the founder's word, called the pull
# request merged and closed its cards, and the founder was asked for `+merge` again over the
# same pull request (#232, #241, #243, #246, #268). PreToolUse and PostToolUse carry the same
# `tool_use_id`, and PostToolUse fires only for a call that succeeded: measured on 2.1.301.
PENDING = "merges-pending.json"
# A merge whose result never came, a failed one among them, is forgotten after a day.
_PENDING_SECONDS = 24 * 3600.0


def bind(ctx: GitContext, record: dict[str, Any] | None, cover: str, session_id: str = "") -> str:
    """Put the founder's word on the pull request it is being used for. The cover it is now.

    Held until the merge is known to have run, the single merge a word allows when it named
    nothing would cover any other merge in the meantime. Moved onto this pull request, its
    own retry is still covered and nothing else is. The word moved is `session_id`'s chat's.
    """
    if cover != ONCE or record is None:
        return cover
    pooled = " ".join(sorted({*_pool(ctx), _entry(record)}))
    config.record_switches(ctx, {config.MERGE_POOL: pooled})
    config.spend_word(ctx, config.APPROVE_MERGE, _chat_key(ctx, session_id))
    return POOLED


def hold(ctx: GitContext, call: str, merge: dict[str, Any]) -> None:
    """File a merge this gate allowed under its tool call, for the PostToolUse that sees it run."""
    now = time.time()
    held = {key: row for key, row in _held(ctx).items()
            if isinstance(row, dict) and now - float(row.get("at") or 0) < _PENDING_SECONDS}
    held[call] = {**merge, "at": now}
    store.write_json(store.tier_b(ctx, PENDING), held)


def _held(ctx: GitContext) -> dict[str, Any]:
    found = store.read_json(store.tier_b(ctx, PENDING), default={})
    return found if isinstance(found, dict) else {}


def ran(ctx: GitContext, call: str) -> dict[str, Any] | None:
    """The merge `call` was allowed as, taken off the file now that it has run. None if none."""
    held = _held(ctx)
    merge = held.pop(call, None)
    if merge is None:
        return None
    store.write_json(store.tier_b(ctx, PENDING), held)
    return merge if isinstance(merge, dict) else None


def queues(tool_name: str, command: str) -> bool:
    """Does this merge only ask GitHub to merge later, once what it requires is met?"""
    if _MERGES_TOOL.search(tool_name):
        return bool(_AUTO_MERGES_TOOL.search(tool_name))
    found = _merge_call(command)
    if isinstance(found, list):
        return "--auto" in _merge_arguments(found)[0]
    return bool(found) and bool(re.search(r"(?:^|\s)--auto\b", command))


def complete(ctx: GitContext, session_id: str, merge: dict[str, Any], transcript_path: str = "",
             agent: str = "", deadline: float | None = None) -> str:
    """Finish a merge that ran: the word spent, the clone's trunk brought level with GitHub's,
    the pull request settled, the cards the merge carried closed, and every other session told
    its baseline moved. What the chat that merged is told: why its local trunk stays behind, or
    "" (decision 0187).

    An auto-merge has only been asked for. The word is spent on it, and the pull request stays
    open until its work is on the trunk, where `reconcile` settles it.

    `transcript_path` is the chat's, and `agent` the agent that merged, if one did: a card
    is not closed while an agent the chat sent off is still at work. `deadline`, on
    `worktree._clock`, is when the trunk's follow must be done (`follow_deadline`).
    """
    from . import inbox, plan, sessions, subagents

    merger = str(merge.get("session") or session_id)
    spend(ctx, merge.get("named"), str(merge.get("cover", "")), _as_number(merge.get("number")),
          merge.get("foreign"), merger)
    _log_the_spend(ctx, merger, merge)
    _note_used(ctx, merger, merge)
    branch = str(merge.get("branch", ""))
    if merge.get("queued"):
        return ""
    _merged_after_it_went(ctx, _as_number(merge.get("number")))
    said = _follow(ctx, str(merge.get("session") or session_id), str(merge.get("base") or ""),
                   deadline)
    if not branch:
        return said
    settle(ctx, branch, MERGED)
    sender = str(merge.get("session", session_id))
    if config.load(ctx).require_task:
        head = str(merge.get("head", branch))
        carrying = still_carrying(ctx, sender, str(merge.get("base") or ""), head)
        # Nor while an agent the chat sent off is still at work, as the Stop gate closes none
        # then: a merge of other files closed the card a subagent was writing under, and its
        # next write was refused as work no card claimed (#318). No event but Stop names the
        # agents at work, so the transcript does, from the last turn that ended with none, less
        # what the chat's last Stop no longer listed as running.
        away = [f"an agent at work ({said})" for said in
                subagents.chat_at_work(ctx, sender, transcript_path, agent)]
        plan.settle_delivered(ctx, sender, list(merge.get("delivered", [])),
                              f"the merge of {head}", lambda card: carrying(card) + away)
    inbox.broadcast(
        ctx, sender,
        f"{branch} was merged. Your baseline is behind — take the base branch in before you "
        "finish, or your diff is measured from the wrong commit.",
    )
    return said


# hooks.json's timeout for pr-opened, and what of it the steps after the trunk's follow keep: the
# pull request settled, the cards closed, the broadcast, the lane back (`mergecheck.after_the_merge`).
MERGE_HOOK_SECONDS = 15.0
_KEPT_AFTER_THE_FOLLOW = 2.0


def follow_deadline(started: float) -> float:
    """When the trunk's follow must be done, on `worktree._clock`, in a hook started at
    `started` on it: whatever asking GitHub already spent comes out of the fetch and the merge,
    and a merge that could not finish is not started (decision 0187)."""
    return started + MERGE_HOOK_SECONDS - _KEPT_AFTER_THE_FOLLOW


def _follow(ctx: GitContext, chat: str, base: str, deadline: float | None = None) -> str:
    """Fast-forward the clone's trunk after a merge into it, under no session of another chat
    than `chat`; what stops it, or "". A merge into another branch, a stack's base, moves
    nothing. Fails open: a merge that ran is finished whatever git or the network says."""
    from . import gitctx, hookio, sessions, worktree

    try:
        if base and base != gitctx.trunk(ctx).name:
            return ""
        records = sessions.live_sessions(ctx)

        def harness(record: Any) -> str:
            return hookio.harness_of(record.session_id, record.worktree)

        # The merging chat's own records, in the main checkout it coordinates from as in its
        # trees, are not another chat's (card 0172).
        mine = next((harness(record) for record in records if record.session_id == chat), "") \
            or hookio.harness_of(chat, str(ctx.worktree_root))
        others = [record for record in records if record.session_id != chat
                  and (not mine or harness(record) != mine)]
        return worktree.follow_the_trunk(ctx, others, deadline)
    except (OSError, subprocess.SubprocessError, gitctx.GitError):
        return ""


def _log_the_spend(ctx: GitContext, session_id: str, merge: dict[str, Any]) -> None:
    """Write a merge the founder's word allowed, once it ran, into the log of their words: which
    chat merged and which pull request (decision 0201)."""
    from . import founder

    cover = str(merge.get("word") or merge.get("cover") or "")
    if cover not in (ONCE, POOLED):
        return
    named = merge.get("named") if isinstance(merge.get("named"), dict) else {}
    number = _as_number(merge.get("number")) or _as_number(named.get("number"))
    founder.spent(ctx, config.APPROVE_MERGE, _chat_key(ctx, session_id), number, cover)


def _merged_after_it_went(ctx: GitContext, number: int) -> None:
    """Record as merged the pull request `number` whose branch had gone from this clone (`GONE`):
    a merge of it ran, which is GitHub's word, and no later word should name it again."""
    if number <= 0:
        return
    for row in _records(ctx).values():
        if row.get(SETTLED_BY) == GONE and _as_number(row.get("number")) == number:
            kept = {key: value for key, value in row.items() if key != SETTLED_BY}
            _write(ctx, {**kept, "state": MERGED, "settled_at": time.time()})


def gated_by(ctx: GitContext, number: int, current: bool = False) -> dict[str, Any] | None:
    """The obligation this merge is judged against, or None to let it through.

    Judged only when the answer would be about the right branch. Every check available
    here reads the CURRENT working tree, so refusing a merge of somebody else's branch on
    the strength of what is checked out now would be a refusal with a reason that is not
    true of the thing refused — which costs a detour and then costs trust.

    A pull request opened before this plugin was installed, or from the website, has no
    obligation on record and is invisible to everything else in this module. It is still
    judged when the call names the checked-out branch, because that is the one case where
    the local checks are known to be about it.
    """
    record = _record_of(ctx, ctx.branch)
    if not record or record.get("state") != OPEN:
        return {"branch": ctx.branch, "base": ""} if current else None
    if not number:
        return record
    # A NAMED number is this branch's only when the record can confirm it. Treating
    # "cannot tell" as "ours" is what refused an unrelated merge with this branch's
    # problems, in a session whose real work was somewhere else entirely (#135). Every
    # record used to carry number 0, because `opened` runs in PreToolUse and never sees
    # the response that contains the number; `learn_number` is what fills it in now.
    return record if number == int(record.get("number") or 0) else None
