"""What a merge's own diff and its own head say about it, asked at `gh pr merge` (decision 0120).

`pullrequest.blockers` asks what stands in a branch's way: a red record, an unproven run, an
unverified finish, findings. This module asks what only the pull request itself can say, read
off git and GitHub when the merge is judged:

* the repository's suite passed on the very commit the merge takes, not on an earlier one;
* GitHub has that same commit as the pull request's head; its checks hold nothing, whatever
  they say ("мы же все локально всегда делаем"), and are one note;
* the branch holds everything its base has, as just fetched;
* the founder's `+merge` was said about this diff: a rebase or a base merge that changes no
  code keeps it (`patch_of`), a code change puts the merge to them again;
* a change to what decides green — CI workflows, Makefiles, test-runner configuration —
  merges on the founder's word, as a review finding does;
* a diff past `FULL_PATH_LOGIC_LINES` lines of logic, or one touching a risky path, merges
  once an `independent-reviewer` has started on the diff as it stands;
* the reviewer's last `VERDICT: <n> blocking` on the diff as it stands, while n is above
  zero, stands in the way (`blocking_review`, listed by `pullrequest.blockers`): a later
  verdict of none, or new code, clears it, and the founder's `+merge` after seeing it merges
  past it, as it does a review finding (#426);
* a migration that loses data — DROP, TRUNCATE, DELETE or UPDATE with no WHERE, in its forward
  half — merges on `+migration`; any other data migration is only noted.

And one merge at a time per repository: a lane, a Tier B lease taken when a merge is allowed
and given back when its result arrives (`pr-opened`), so two sessions never both judge
against a trunk the other is about to move.

Every question git or GitHub cannot answer here answers nothing: a gate that refuses on its
own failure refuses every merge of a repository it cannot read.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from typing import Any

from . import config, projectfiles, sqlscan, store, testcount
from .gitctx import GitContext

# Past this many changed lines of logic a pull request has outgrown the short path and needs
# an independent review before it merges. Where it comes from: review finds about 60% of the
# defects in a diff under 50 lines and about 26% in one over 1000; the founder's plan put the
# line at ~100 ("короткий путь вырос больше чем на ~100 строк логики").
FULL_PATH_LOGIC_LINES = 100

# How long a merge holds the lane before it is taken for a merge that died: one whose result
# never came back, so `pr-opened` never gave it back.
LANE_SECONDS = 15 * 60
LANE_FILE = "merge-lane.json"

# Everything this asks of the network shares this many seconds, inside the fifteen the harness
# gives `pre-tool` — past which it refuses the call (decision 0069) — and which can also spend
# up to five waiting for the founder's word.
NETWORK_SECONDS = 6.0
_ONE_CALL_SECONDS = 3.0
# How long a call sent SIGTERM has to clean up before SIGKILL; inside the same fifteen.
_STOP_SECONDS = 1.0

# Where the reviews started on a branch are kept: the diffs (`patch_of`) each one began on.
REVIEWS_DIR = "reviews"
REVIEWS_KEPT = 8
REVIEWER = "independent-reviewer"
# What each review began on, by the agent's id, and what each came back with.
STARTED = "started"
VERDICTS = "verdicts"
# The line plugin/agents/independent-reviewer.md ends its reply with, bold or not, on a line of its
# own. Not its reply's last line: two of the four real replies on this machine put the files they
# read after it, as the harness asks every agent to. A draft quoted (`>`) or fenced, or a verdict
# named mid-sentence, is no verdict.
_VERDICT = re.compile(r"(?i)[\s*_`]*VERDICT\b\W{0,6}(\d+)\s+blocking")
_FENCE = re.compile(r"\s*(?:```|~~~)")

# How each item begins on a merge's list, which is how the refusal knows whose it is.
NOT_GREEN_AT_HEAD = "the suite has not passed on"
GITHUB_MOVED = "GitHub has"
BEHIND = "behind its base:"
LANE_TAKEN = "another session is merging"
CODE_CHANGED = "the code changed since the founder's `+merge`"
UNREVIEWED = "no independent review of this diff"
DESTRUCTIVE = "a migration here loses data"

# Each of these the session clears with nothing asked of the founder: a run, a wait, a rebase,
# a fetch, a review.
_THE_SESSIONS = (NOT_GREEN_AT_HEAD, GITHUB_MOVED, BEHIND, LANE_TAKEN, UNREVIEWED)

# How the notes an allowed merge carries begin.
NO_LOCAL_COMMAND = "no local CI command"
DATA_NOTED = "data migration, noted"
CHECKS_NOT_REQUIRED = "GitHub's checks are not required: on"
NOT_FETCHED = "not fetched"

# What a tool writes whole, under a name of its own, and marks no other way (JSON and YAML open
# with no comment to say so): package managers' lock files, source maps, and Jest's and
# drizzle-kit's snapshots. What else a tool writes says so itself, in its header or in
# `.gitattributes` (`_generated`).
_TOOL_WRITTEN_NAMES = frozenset({"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "go.sum"})
_TOOL_WRITTEN_SUFFIXES = (".lock", ".lockb", ".map", ".snap", "_snapshot.json")
# What no line of runs, by its extension and wherever it lies: prose, data tables, SVG images.
# A binary file changes no line git counts. `docs/` holds code too: fuddy's article tools.
_NOT_CODE_SUFFIXES = sqlscan.PROSE_SUFFIXES | {".csv", ".tsv", ".svg"}

# A file that says it is generated, in the comments that open it: Go's `// Code generated … DO
# NOT EDIT.`, `@generated` (Cargo, Poetry, Relay, Buck), and the `DO NOT EDIT` or `DO NOT
# MODIFY` of protoc, Dart's build_runner and most others. Upper case, as they write it: "do not
# edit this without …" in a hand-written file's comment is a note to a person.
_GENERATED_MARK = re.compile(r"@generated\b|\bDO NOT (?:EDIT|MODIFY)\b")
_COMMENT_LINE = re.compile(r"\s*(?:$|//|#|/\*|\*|--|<!--|;|\"\"\"|''')")
_HEADER_LINES = 40
# Or the repository says so in `.gitattributes`: GitHub's `linguist-generated` and
# `linguist-vendored`. One marked `-diff` needs no asking: git counts none of its lines.
_ATTRIBUTES = ("linguist-generated", "linguist-vendored")

# The places a short change still takes the full path, by the words a path is made of: each
# component split at `_ . -` and where camelCase turns, a word or its plural. A heuristic, and
# said to be one (decision 0133): a path's words name what its code is about more often than not.
# Measured on fuddy's 1,230 merged changes: it fires on 365 (30%), the list before it, which
# matched inside words (`authors`), on 338 (27%); `session` adds most of that, scrapers' among it.
# Not a test's file, and not prose.
# Migrations are `projectfiles.is_migration_path`; SQL and env files are known by their names.
_RISKY_WORDS = (
    ("auth", frozenset({"auth", "authn", "authz", "authentication", "authenticate",
                        "authenticator", "authorization", "authorize", "authorizer", "oauth",
                        "login", "logout", "signin", "signup", "password", "permission", "jwt",
                        "session", "security"})),
    ("routes", frozenset({"route", "router", "url", "endpoint", "middleware"})),
    ("payments", frozenset({"payment", "billing", "stripe", "checkout", "invoice",
                            "subscription", "purchase", "refund", "wallet"})),
)
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
_RISKY_NAMES = (
    ("SQL", re.compile(r"(?i)\.sql$")),
    ("env", re.compile(r"(?i)(?:^|/)\.env(?:\.[^/]+)?$|\.env$")),
)

# The files that decide what a green run is. Narrow on purpose, because each one is put to the
# founder: CI workflows and their actions, Makefiles, the hooks that run checks, and the
# runners' own configuration — where a test can be skipped, ignored or deselected. Every
# `conftest.py`: one deeper than the root skips, deselects and ignores the tests below it as the
# root's does the whole suite's (decision 0133). `pyproject.toml` is not here: it carries the
# dependencies, and asking about every dependency bump would make the word noise.
_DECIDES_GREEN = re.compile(
    r"(?:^|/)(?:\.github/(?:workflows|actions)/.+|(?:GNU)?[Mm]akefile|[^/]+\.mk"
    r"|\.gitlab-ci\.ya?ml|\.circleci/.+|Jenkinsfile|azure-pipelines\.ya?ml"
    r"|\.pre-commit-config\.ya?ml|lefthook\.ya?ml|\.husky/.+|tox\.ini|noxfile\.py|pytest\.ini"
    r"|conftest\.py|(?:jest|vitest|playwright)\.config\.[cm]?[jt]s)$")

@dataclass
class Judged:
    """What `judge` found: `problems` hold the merge, `notes` are said once it has run, and
    `migration_word` is the `+migration` it is allowed on, spent once it has run."""

    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    migration_word: bool = False

    def held(self) -> dict[str, Any]:
        """What the held merge carries to `after_the_merge`."""
        return {"notes": self.notes, "migration_word": self.migration_word}


@dataclass
class _Diff:
    """The pull request as git has it: the ref it is measured from, the commit it merges, and
    each file it changes with how many lines (0 for a binary one)."""

    trunk: str
    head: str
    changed: dict[str, int]


def the_sessions(problem: str) -> bool:
    """Is this item one the session clears with nothing asked of the founder?"""
    return problem.startswith(_THE_SESSIONS)


def decides_green(path: str) -> bool:
    """Is `path` one of the files that decide what a green run is (`_DECIDES_GREEN`)?"""
    return bool(_DECIDES_GREEN.search(path.replace("\\", "/")))


def judge(ctx: GitContext, record: dict[str, Any], base: str, branch: str, session_id: str,
          transcript_path: str) -> Judged:
    """Everything the pull request of `branch` (its record `record`, merging into `base`) says
    against its merge now, and what it notes. Asked in the tree the merge runs in."""
    judged = Judged()
    diff = _diff_of(ctx, record, base, branch)
    if not diff.head:
        return judged
    deadline = time.monotonic() + NETWORK_SECONDS
    _green_at_head(ctx, branch, diff.head, judged)
    _github(ctx, int(record.get("number") or 0), diff.head, deadline, judged)
    _behind(ctx, str(record.get("into") or base), branch, diff.head, deadline, judged)
    if diff.trunk:
        patch = patch_of(ctx, record, diff.head)
        _since_the_word(ctx, record, diff.head, patch, judged)
        _route(ctx, diff, branch, patch, judged)
        _founders_word_on(ctx, record, diff, session_id, transcript_path, judged)
    return judged


def standing(ctx: GitContext, record: dict[str, Any], base: str, branch: str) -> list[str]:
    """What `judge` would hold of this diff that git alone answers: the review its size or
    places ask for, what decides green, and a migration that loses data. For the Stop's hand-off
    and the status, which judge no merge and must not call ready what the merge then refuses."""
    judged = Judged()
    diff = _diff_of(ctx, record, base, branch)
    if diff.head and diff.trunk:
        _route(ctx, diff, branch, patch_of(ctx, record, diff.head), judged)
        _founders_word_on(ctx, record, diff, "", "", judged)
    return judged.problems


def _diff_of(ctx: GitContext, record: dict[str, Any], base: str, branch: str) -> _Diff:
    """The pull request's diff: from where its branch left the branch it merges into, to the
    commit the merge takes."""
    trunk = _trunk(ctx, record, base)
    head = head_of(ctx, record, branch)
    listed = _git(ctx, ["diff", "--numstat", "--no-renames", f"{trunk}...{head}"]) \
        if trunk and head else None
    changed: dict[str, int] = {}
    for line in (listed or "").splitlines():
        added, removed, path = (line.split("\t", 2) + ["", ""])[:3]
        if path:
            changed[path] = int(added) + int(removed) if added.isdigit() and removed.isdigit() else 0
    return _Diff(trunk, head, changed)


def _trunk(ctx: GitContext, record: dict[str, Any], base: str) -> str:
    """The ref the pull request is measured from: the branch it was opened into (a stack's,
    below it), else its base; the remote's copy before the local one. "" where neither is."""
    from .gitctx import copy_of

    return next((ref for ref in (copy_of(ctx, name) for name in (str(record.get("into") or ""), base))
                 if ref), "")


def head_of(ctx: GitContext, record: dict[str, Any], branch: str) -> str:
    """The commit a merge of this pull request takes: the head this clone last pushed or
    fetched under GitHub's name for it, else the local branch (decision 0089). "" if neither."""
    for ref in (f"refs/remotes/origin/{record.get('branch') or branch}", f"refs/heads/{branch}"):
        found = _git(ctx, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"])
        if found and found.strip():
            return found.strip()
    return ""


def patch_of(ctx: GitContext, record: dict[str, Any], head: str) -> str:
    """The pull request's diff at `head` as one id, `git patch-id --stable` over the diff with
    no context lines: the same for the same change whatever it was rebased onto or merged
    with. With git's three lines of context a trunk change beside a hunk changed the id, and a
    clean rebase put the merge to the founder again. "" where git cannot say."""
    trunk = _trunk(ctx, record, str(record.get("base") or "main"))
    text = _git(ctx, ["diff", "-U0", "--no-color", "--no-ext-diff", f"{trunk}...{head}"]) \
        if trunk and head else None
    if not text:
        return ""
    found = _git(ctx, ["patch-id", "--stable"], given=text)
    return (found or "").split(" ", 1)[0].strip()


# ---------------------------------------------------------------------------------------------
# The run, locally and on GitHub.


def _green_at_head(ctx: GitContext, branch: str, head: str, judged: Judged) -> None:
    """The repository's suite must have passed on the tree of `head`. A branch with no green at
    all is `evidence.unproven`'s to name already; a repository with no command to run and
    nothing ever run is told so, and not held."""
    from . import evidence

    if evidence.last_green(ctx, branch) is None:
        if not _a_local_command(ctx):
            judged.notes.append(f"{NO_LOCAL_COMMAND} here (no `make check`, no runner, no "
                                "`test_command`): no local green was asked of this merge")
        return
    tree = (_git(ctx, ["rev-parse", "--verify", "--quiet", f"{head}^{{tree}}"]) or "").strip()
    if not tree or evidence.suite_passed_on(ctx, tree, branch):
        return
    judged.problems.append(
        f"{NOT_GREEN_AT_HEAD} {head[:8]}, the commit this merge takes: the last green seen on "
        f"{branch} was of another commit. `git push` runs the checks on it in the pre-push "
        "hook, and the session's next finish runs the suite; a run in the session's own shell "
        "is not one this plugin watched")


def _a_local_command(ctx: GitContext) -> bool:
    """Has this repository a command the pre-push hook or the Stop gate would run?"""
    makefile = ctx.worktree_root / "Makefile"
    if makefile.is_file() and re.search(r"(?m)^check(?:-fast)?:",
                                        makefile.read_text(encoding="utf-8", errors="replace")):
        return True
    return bool(config.load(ctx).test_command or config.detect_test_command(ctx.worktree_root))


def _github(ctx: GitContext, number: int, head: str, deadline: float, judged: Judged) -> None:
    """GitHub's head of the pull request must be `head`, so that what merges is what passed
    here. Its checks hold nothing: everything is run locally, and on a free plan whose minutes
    run out most jobs never start. What they said is one note, read off the same call."""
    view = _gh_json(ctx, ["pr", "view", str(number), "--json", "headRefOid,statusCheckRollup"],
                    deadline) if number else None
    if not isinstance(view, dict):
        return
    theirs = str(view.get("headRefOid") or "")
    if theirs and theirs != head:
        judged.problems.append(
            f"{GITHUB_MOVED} {theirs[:8]} as the head of #{number}, and this clone would judge "
            f"{head[:8]}: fetch the branch, or push it, so that what is judged is what merges")
        return
    _note_the_checks(head, view.get("statusCheckRollup"), judged)


def _note_the_checks(head: str, rollup: Any, judged: Judged) -> None:
    """The checks of `rollup` (`statusCheckRollup`) that did not pass, as one note."""
    unpassed = sorted({str(check.get("name") or check.get("context") or "a check")
                       for check in rollup if isinstance(check, dict) and not _passed(check)}) \
        if isinstance(rollup, list) else []
    if unpassed:
        judged.notes.append(
            f"{CHECKS_NOT_REQUIRED} {head[:8]} did not pass or has not finished: "
            f"{', '.join(unpassed[:4])}{' …' if len(unpassed) > 4 else ''} (the local green on "
            "this commit is what was required)")


def _passed(check: dict[str, Any]) -> bool:
    """Did this check of `statusCheckRollup` finish and pass, or was it skipped?"""
    state = str(check.get("conclusion") or check.get("state") or "").upper()
    return str(check.get("status") or "COMPLETED").upper() == "COMPLETED" and \
        state in ("SUCCESS", "NEUTRAL", "SKIPPED")


# ---------------------------------------------------------------------------------------------
# The branch against its base, and the word against the diff.


def _behind(ctx: GitContext, into: str, branch: str, head: str, deadline: float,
            judged: Judged) -> None:
    """Is the branch missing commits of `origin/<into>`, fetched now where that can be done in
    time? The copy fetched last is used, and said to be, where it cannot."""
    if not into or _git(ctx, ["remote", "get-url", "origin"]) is None:
        return
    if _git(ctx, ["fetch", "--quiet", "--no-tags", "origin", into],
            timeout=_left(deadline)) is None:
        judged.notes.append(f"origin/{into} {NOT_FETCHED} in time: judged against the copy "
                            "this clone fetched last")
    ref = f"refs/remotes/origin/{into}"
    if not _git(ctx, ["rev-parse", "--verify", "--quiet", ref]) or \
            _code(ctx, ["merge-base", "--is-ancestor", ref, head]) != 1:
        return
    lacking = (_git(ctx, ["rev-list", "--count", f"{head}..{ref}"]) or "?").strip()
    judged.problems.append(
        f"{BEHIND} {branch} lacks {lacking} commit(s) of origin/{into}. Bring it up to date "
        f"(`git rebase origin/{into}` or `git merge origin/{into}`), push, and let the checks "
        "pass on the result: one that changes no code of the pull request keeps the founder's "
        "word")


def _since_the_word(ctx: GitContext, record: dict[str, Any], head: str, patch: str,
                    judged: Judged) -> None:
    """Was the founder's `+merge` said about this diff? Recorded with the commit and the diff it
    named (`pullrequest._note_the_commits`): another commit with the same diff is a rebase or a
    base merge and keeps it; another diff is new code they have not seen."""
    from . import pullrequest

    record = _current(ctx, record)
    said_on = str(record.get(pullrequest.MERGE_ACCEPTED_ON) or "")
    said_about = str(record.get(pullrequest.MERGE_ACCEPTED_PATCH) or "")
    if not said_about or not patch or said_on == head or patch == said_about:
        return
    judged.problems.append(
        f"{CODE_CHANGED} on {said_on[:8]}: the pull request's diff is not the one they accepted. "
        "Show them what is new; their next `+merge` covers it as it stands. A rebase that "
        f"changes no code would have kept it. What is new: git diff {said_on[:8]} {head[:8]}")


def _current(ctx: GitContext, record: dict[str, Any]) -> dict[str, Any]:
    """`record` as it is on file now: the founder's word may have been read back since."""
    from . import pullrequest

    named = str(record.get("branch") or "")
    return next((row for row in pullrequest.outstanding(ctx) if row.get("branch") == named),
                record)


# ---------------------------------------------------------------------------------------------
# The route: how big, and where.


def logic_lines(ctx: GitContext, diff: _Diff) -> int:
    """The changed lines that are logic: not a test's, not prose, and not what a tool wrote."""
    counted = {path: lines for path, lines in diff.changed.items()
               if lines and not testcount.a_test_path(path, ctx) and not _not_logic_by_name(path)}
    generated = _generated(ctx, diff, sorted(counted))
    return sum(lines for path, lines in counted.items() if path not in generated)


def _not_logic_by_name(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return name in _TOOL_WRITTEN_NAMES or name.endswith(_TOOL_WRITTEN_SUFFIXES) or _not_code(name)


def _not_code(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in _NOT_CODE_SUFFIXES


def _generated(ctx: GitContext, diff: _Diff, paths: list[str]) -> set[str]:
    """Those of `paths` the repository's attributes or their own header call generated: at the
    head, or where the trunk has them for a file the pull request removes."""
    if not paths:
        return set()
    marked = _by_attributes(ctx, diff.head, paths)
    unmarked = [path for path in paths if path not in marked]
    heads = _headers(ctx, diff.head, unmarked)
    gone = [path for path in unmarked if path not in heads]
    heads.update(_headers(ctx, diff.trunk, gone) if gone and diff.trunk else {})
    return marked | {path for path, head in heads.items() if _GENERATED_MARK.search(head)}


def _by_attributes(ctx: GitContext, rev: str, paths: list[str]) -> set[str]:
    """Those of `paths` `.gitattributes` at `rev` marks generated or vendored. A git before 2.40
    has no `--source`, and answers with the attributes of the tree checked out."""
    given = "".join(f"{path}\0" for path in paths)
    asked = ["check-attr", "-z", *_ATTRIBUTES, "--stdin"]
    out = _git(ctx, [*asked[:2], f"--source={rev}", *asked[2:]], given=given)
    fields = (out if out is not None else _git(ctx, asked, given=given) or "").split("\0")
    return {path for path, value in zip(fields[0::3], fields[2::3]) if value in ("set", "true")}


def _headers(ctx: GitContext, rev: str, paths: list[str]) -> dict[str, str]:
    """The comments that open each of `paths` at `rev`, read in one `git cat-file --batch`;
    a path `rev` lacks is not in it."""
    out = _git(ctx, ["cat-file", "--batch"], given="".join(f"{rev}:{path}\n" for path in paths))
    raw = (out or "").encode("utf-8", "surrogateescape")
    found: dict[str, str] = {}
    at = 0
    for path in paths:
        end = raw.find(b"\n", at)
        if end < 0:
            break
        fields = raw[at:end].split()
        at = end + 1
        if len(fields) == 3 and fields[2].isdigit():
            body = raw[at:at + int(fields[2])]
            at += int(fields[2]) + 1
            found[path] = _opening_comments(body.decode("utf-8", "replace"))
    return found


def _opening_comments(text: str) -> str:
    """The lines of `text` before its first line of code, at most `_HEADER_LINES`."""
    kept = []
    for line in text.splitlines()[:_HEADER_LINES]:
        if not _COMMENT_LINE.match(line):
            break
        kept.append(line)
    return "\n".join(kept)


def risky_places(changed: dict[str, int], ctx: GitContext | None = None) -> dict[str, list[str]]:
    """The risky kinds of place the diff touches, each with the files it touches there; a test
    of `ctx`'s runners is none."""
    found: dict[str, list[str]] = {}
    for path in sorted(changed):
        if testcount.a_test_path(path, ctx) or _not_code(path):
            continue
        kinds = _risky_kinds(path)
        kinds += ["migrations"] if projectfiles.is_migration_path(path) else []
        for kind in kinds:
            found.setdefault(kind, []).append(path)
    return found


def _risky_kinds(path: str) -> list[str]:
    """The kinds of `_RISKY_WORDS` a word of `path` names, and of `_RISKY_NAMES` its name."""
    words = {word.lower() for part in path.replace("\\", "/").split("/") for word in _WORD.findall(part)}
    words |= {word[:-1] for word in words if word.endswith("s")}
    return [kind for kind, named in _RISKY_WORDS if words & named] + \
        [kind for kind, pattern in _RISKY_NAMES if pattern.search(path)]


def _route(ctx: GitContext, diff: _Diff, branch: str, patch: str, judged: Judged) -> None:
    """A diff past the short path needs a review started on it as it stands."""
    lines = logic_lines(ctx, diff)
    places = risky_places(diff.changed, ctx)
    if (lines <= FULL_PATH_LOGIC_LINES and not places) or (patch and patch in _reviewed(ctx, branch)):
        return
    why = [f"it changes {lines} lines of logic (the short path ends at "
           f"{FULL_PATH_LOGIC_LINES})"] if lines > FULL_PATH_LOGIC_LINES else []
    why += [f"it touches {kind} ({', '.join(paths[:3])})" for kind, paths in places.items()]
    judged.problems.append(
        f"{UNREVIEWED}: {'; '.join(why)}. Such a change takes the full path: spawn the "
        "`independent-reviewer` agent in this pull request's tree on its diff, act on what it "
        "finds, and merge. Its start on the diff as it stands is what counts; a commit that "
        "changes the code after it asks for another")


def note_a_review(ctx: GitContext, agent_type: str, agent_id: str = "") -> None:
    """Record that an `independent-reviewer` started in this tree on the diff its branch's pull
    request has now, and under its id what it began on, which its verdict is about. Called at
    SubagentStart, the one event that names the agent's kind."""
    if agent_type.rsplit(":", 1)[-1] != REVIEWER or not ctx.branch:
        return
    # At the tree's own HEAD, which is what the agent reads; the pushed copy may be behind it.
    patch = patch_of(ctx, _record_here(ctx), "HEAD")
    if not patch:
        return
    began = {agent_id: {"patch": patch, "head": ctx.head}} if agent_id else {}
    try:
        with store.guarded_json(_reviews_file(ctx, ctx.branch), default={}) as box:
            held = box[0] if isinstance(box[0], dict) else {}
            kept = [p for p in held.get("patches") or [] if p != patch]
            box[0] = {**held, "branch": ctx.branch, "at": time.time(),
                      "patches": (kept + [patch])[-REVIEWS_KEPT:],
                      STARTED: _last({**_kept(held, STARTED), **began})}
    except (store.LockTimeout, OSError):
        # The agent starts all the same (`subagent-brief` fails open); the merge then asks for
        # a review this record would have shown, which is one more spawn and nothing worse.
        return


def _record_here(ctx: GitContext) -> dict[str, Any]:
    """The open pull request of the branch this tree has checked out, or one into the trunk as
    a pull request of it would be: what its diff is measured against."""
    from . import pullrequest
    from .gitctx import trunk

    return next((row for row in pullrequest.outstanding(ctx)
                 if pullrequest.local_branch(row) == ctx.branch),
                {"branch": ctx.branch, "base": trunk(ctx).name or "main"})


def _reviewed(ctx: GitContext, branch: str) -> list[str]:
    """The diffs an `independent-reviewer` started on, on `branch`."""
    found = store.read_json(_reviews_file(ctx, branch), default={})
    return [str(p) for p in found.get("patches") or []] if isinstance(found, dict) else []


def _reviews_file(ctx: GitContext, branch: str):
    """Where the reviews of `branch` are kept: what each began on and came back with."""
    from . import evidence

    return store.tier_b(ctx, REVIEWS_DIR, f"{evidence._record_name(branch)}.json")


def _kept(held: dict[str, Any], key: str) -> dict[str, dict[str, Any]]:
    """The rows of `held[key]`, by agent id, that are rows."""
    rows = held.get(key)
    return {str(k): v for k, v in rows.items() if isinstance(v, dict)} if isinstance(rows, dict) else {}


def _last(rows: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The `REVIEWS_KEPT` newest of `rows`, in the order they were added."""
    return dict(list(rows.items())[-REVIEWS_KEPT:])


# ---------------------------------------------------------------------------------------------
# What the reviewer came back with (#426).


def verdict_in(text: str) -> int | None:
    """How many blocking findings a reviewer's reply says it has: its last verdict on a line of
    its own, outside a quote or a fenced block. None where it says none in that form ("Verdict:
    approve." is not a count)."""
    found, fenced = None, False
    for line in (text or "").splitlines():
        if _FENCE.match(line):
            fenced = not fenced
            continue
        verdict = None if fenced else _VERDICT.match(line)
        found = int(verdict.group(1)) if verdict else found
    return found


def heard_a_review(ctx: GitContext, agent_id: str, reply: str, at: float = 0.0) -> bool:
    """Record the verdict of the `independent-reviewer` `agent_id`, which came back at `at`
    (now, where 0) with `reply`, against the diff it began on. Whether that is new.

    Heard twice, from its result and again from the transcript, it is recorded once. One whose
    start was not recorded (before 2.24.3, or a lock that timed out) is about the tree's HEAD,
    where it came back after HEAD was committed; else nobody can say what it read."""
    blocking = verdict_in(reply)
    if blocking is None or not agent_id:
        return False
    branch, row = _a_verdict(ctx, agent_id, blocking, at or time.time())
    if row is None:
        return False
    try:
        with store.guarded_json(_reviews_file(ctx, branch), default={}) as box:
            held = box[0] if isinstance(box[0], dict) else {}
            box[0] = {**held, "branch": branch,
                      VERDICTS: _last({**_kept(held, VERDICTS), agent_id: row})}
    except (store.LockTimeout, OSError):
        return False
    return True


def _a_verdict(ctx: GitContext, agent_id: str, blocking: int,
               at: float) -> tuple[str, dict[str, Any] | None]:
    """The branch `agent_id`'s verdict of `blocking`, come back at `at`, is about, and the row
    it is kept as there: the diff and commit it began on and the count. The branch its start was
    recorded on, wherever the reply is heard; this tree's, at its HEAD, only for a review whose
    start no branch recorded. No row where it is on record already or nobody can say what it read.

    A clean reply of a review started on another branch, filed against this one's HEAD, let a
    blocking verdict here merge (found reviewing 2.25.0)."""
    branch, began = _started_on(ctx, agent_id)
    if not branch:
        # Only where a review of this tree's branch started: heard from any tree, an unrecorded
        # reply was filed under whichever branch heard it.
        here = bool(ctx.branch) and _reviews_file(ctx, ctx.branch).is_file()
        branch, began = ctx.branch, (_began_at_head(ctx, at) if here else {})
    held = store.read_json(_reviews_file(ctx, branch), default={}) if branch else {}
    held = held if isinstance(held, dict) else {}
    if not began.get("patch") or (_kept(held, VERDICTS).get(agent_id) or {}).get("blocking") == blocking:
        return branch, None
    return branch, {"patch": str(began["patch"]), "head": str(began.get("head") or ""),
                    "blocking": blocking, "at": at}


def _started_on(ctx: GitContext, agent_id: str) -> tuple[str, dict[str, Any]]:
    """The branch whose reviews record `agent_id`'s start, and what it began on; ("", {})."""
    folder = store.tier_b(ctx, REVIEWS_DIR)
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        held = store.read_json(path, default={})
        began = _kept(held, STARTED).get(agent_id) if isinstance(held, dict) else None
        if began and held.get("branch"):
            return str(held["branch"]), began
    return "", {}


def _began_at_head(ctx: GitContext, at: float) -> dict[str, str]:
    """The diff at the tree's HEAD, as a review that came back at `at` read it: {} where HEAD
    was committed after that."""
    committed = (_git(ctx, ["log", "-1", "--format=%ct", "HEAD"]) or "").strip()
    if not committed.isdigit() or int(committed) > at:
        return {}
    return {"patch": patch_of(ctx, _record_here(ctx), "HEAD"), "head": ctx.head}


def hear_the_reviews(ctx: GitContext, transcript_path: str) -> int:
    """Record every `independent-reviewer` verdict the chat's transcript holds that no hook
    recorded, each under the branch it reviewed: a reviewer sent to the background replies in a
    task notification, which no hook is handed. Read only where a review has started here; heard
    from a tree on another branch, a verdict was filed under that one, and the branch it
    reviewed merged past it (found reviewing 2.25.0)."""
    from . import subagents

    # Wherever the merge or the Stop runs: each reply is filed under the branch it reviewed.
    folder = store.tier_b(ctx, REVIEWS_DIR)
    if not transcript_path or not folder.is_dir() or not any(folder.glob("*.json")):
        return 0
    return sum(heard_a_review(ctx, agent, reply, at)
               for agent, reply, at in subagents.came_back(transcript_path, REVIEWER))


def blocking_review(ctx: GitContext, record: dict[str, Any], branch: str) -> list[str]:
    """The reviewer's verdict on `branch`'s pull request (its record `record`) while it blocks,
    as one item of its blockers; none where it does not.

    The newest verdict about the diff the merge takes: one on the same diff (`patch_of`, so a
    rebase keeps it), or a blocking one on a commit the merge takes a part of, as when the
    review read a commit not pushed yet. A clean one counts only on the same diff."""
    from . import pullrequest

    held = store.read_json(_reviews_file(ctx, branch), default={}) if branch else {}
    verdicts = list(_kept(held, VERDICTS).values()) if isinstance(held, dict) else []
    head = head_of(ctx, record, branch) if verdicts else ""
    patch = patch_of(ctx, record, head) if head else ""
    about = [row for row in verdicts if _about(ctx, row, head, patch)]
    latest = max(about, key=lambda row: float(row.get("at") or 0), default=None)
    if latest is None or int(latest.get("blocking") or 0) <= 0:
        return []
    return [f"{pullrequest.REVIEW_BLOCKING}{int(latest['blocking'])} blocking issue(s) in the "
            f"diff it read ({str(latest.get('patch'))[:8]}). Fix them and spawn the "
            "`independent-reviewer` again on the result: its `VERDICT: 0 blocking` clears this, "
            "and so does new code. Or show the founder what it found: their `+merge` after "
            "seeing this merges past it"]


def _about(ctx: GitContext, row: dict[str, Any], head: str, patch: str) -> bool:
    """Is the verdict `row` about the diff at `head` (`patch`)?"""
    if patch and row.get("patch") == patch:
        return True
    then = str(row.get("head") or "")
    return bool(head and then and int(row.get("blocking") or 0) > 0) and \
        (then == head or _code(ctx, ["merge-base", "--is-ancestor", head, then]) == 0)


# ---------------------------------------------------------------------------------------------
# What only the founder decides: what green means, and data a migration loses.


def _founders_word_on(ctx: GitContext, record: dict[str, Any], diff: _Diff, session_id: str,
                      transcript_path: str, judged: Judged) -> None:
    """The items of this diff that wait on the founder, without those they have decided. Their
    word may be in the transcript and nowhere else, so it is read back first."""
    from . import founder

    ci_files = sorted(path for path in diff.changed if decides_green(path))
    losing, data = _migrations(ctx, diff)
    if ci_files or losing:
        founder.catch_up(ctx, session_id, transcript_path)
    if ci_files:
        _what_decides_green(ctx, record, ci_files, judged)
    if data:
        judged.notes.append(f"{DATA_NOTED}, not held: {', '.join(data[:6])}")
    if losing:
        _losing_data(ctx, losing, judged)


def _what_decides_green(ctx: GitContext, record: dict[str, Any], ci_files: list[str],
                        judged: Judged) -> None:
    """The change to `ci_files`, on the list until the founder's word after seeing it."""
    from . import pullrequest

    item = (f"{pullrequest.DECIDES_GREEN}{', '.join(ci_files[:6])} — the files that say what a "
            "green run is. A change to them merges on the founder's word: their `+merge` sent "
            "after seeing this takes it off this pull request's list")
    if item not in (_current(ctx, record).get(pullrequest.FINDINGS_ACCEPTED) or []):
        judged.problems.append(item)


def _losing_data(ctx: GitContext, losing: list[str], judged: Judged) -> None:
    """The migrations that lose data, allowed on `+migration` and on the list without it."""
    if config.approved(ctx, config.APPROVE_MIGRATION):
        judged.migration_word = True
    else:
        judged.problems.append(
            f"{DESTRUCTIVE}: {', '.join(losing[:6])} — a DROP, a TRUNCATE, or a DELETE or UPDATE "
            "with no WHERE, in its forward half. The tests pass either way and the loss shows "
            "only in production. Show the founder the statement and what it loses; when they "
            "accept it they say `+migration`, which allows this merge once")


def _migrations(ctx: GitContext, diff: _Diff) -> tuple[list[str], list[str]]:
    """The migrations of the diff that lose data, and the other data migrations among them: what
    each file finds at the head that it did not where the branch left its base."""
    left = (_git(ctx, ["merge-base", diff.trunk, diff.head]) or "").strip() or diff.trunk
    losing, data = [], []
    for path in sorted(diff.changed):
        if not projectfiles.is_migration_path(path):
            continue
        kinds = {found.kind for found in
                 sqlscan.added(_text_at(ctx, left, path), _text_at(ctx, diff.head, path), path)}
        if kinds & {sqlscan.SCHEMA, sqlscan.ROWS}:
            losing.append(path)
        elif sqlscan.DATA in kinds:
            data.append(path)
    return losing, data


def _text_at(ctx: GitContext, rev: str, path: str) -> str:
    """`path` as `rev` has it; "" where it has none."""
    return _git(ctx, ["show", f"{rev}:{path}"]) or ""


# ---------------------------------------------------------------------------------------------
# The lane.


def lane_holder(ctx: GitContext) -> dict[str, Any] | None:
    """The merge holding this repository's lane now, or None where none does."""
    held = store.read_json(store.tier_b(ctx, LANE_FILE), default=None)
    if not isinstance(held, dict) or time.time() - float(held.get("at") or 0) > LANE_SECONDS:
        return None
    return held


def take_the_lane(ctx: GitContext, session_id: str, record: dict[str, Any]) -> str:
    """Take the lane for this session's merge of `record`'s pull request. "" once it is this
    session's; otherwise why not, naming the merge that holds it."""
    from . import sessions

    with store.guarded_json(store.tier_b(ctx, LANE_FILE), default={}) as box:
        held = box[0] if isinstance(box[0], dict) else {}
        fresh = time.time() - float(held.get("at") or 0) <= LANE_SECONDS
        if fresh and held.get("session") and held.get("session") != session_id:
            ago = int(time.time() - float(held.get("at") or 0))
            return (f"claude-bestpractice: {LANE_TAKEN} in this repository: "
                    f"{_called(held)} by {sessions.called(ctx, str(held['session']))}, "
                    f"judged {ago}s ago. Merges go one at a time, so that each is judged against "
                    f"the trunk the one before it left. Wait for it and merge again; the lane "
                    f"frees itself {LANE_SECONDS // 60} minutes after it was taken if that merge "
                    "never reports back.")
        box[0] = {"session": session_id, "at": time.time(),
                  "number": int(record.get("number") or 0), "branch": str(record.get("branch") or "")}
    return ""


def _give_back_the_lane(ctx: GitContext, session_id: str) -> None:
    """Free the lane where `session_id`'s merge holds it, and leave anybody else's."""
    with store.guarded_json(store.tier_b(ctx, LANE_FILE), default={}) as box:
        if isinstance(box[0], dict) and box[0].get("session") == session_id:
            box[0] = {}


def _called(held: dict[str, Any]) -> str:
    """The merge holding the lane, as a refusal names it."""
    return f"#{held['number']}" if held.get("number") else f"the pull request of {held.get('branch')}"


def after_the_merge(ctx: GitContext, merge: dict[str, Any]) -> str:
    """Once a merge has run: give its lane back, spend the `+migration` it was allowed on, and
    say what it noted. The notes, "" for none."""
    _give_back_the_lane(ctx, str(merge.get("session") or ""))
    held = merge.get("mergecheck") if isinstance(merge.get("mergecheck"), dict) else {}
    if held.get("migration_word"):
        config.clear_switch(ctx, config.APPROVE_MIGRATION)
    notes = [str(note) for note in held.get("notes") or []]
    return ("claude-bestpractice: the merge noted, for the founder where it matters:\n"
            + "\n".join(f"  - {note}" for note in notes)) if notes else ""


# ---------------------------------------------------------------------------------------------
# git and gh.


def _git(ctx: GitContext, args: list[str], timeout: float = 30.0, given: str | None = None) -> str | None:
    """What one git command prints; None when it fails or cannot run in time."""
    proc = _run(ctx, ["git", *args], timeout, given)
    return proc.stdout if proc is not None and proc.returncode == 0 else None


def _code(ctx: GitContext, args: list[str]) -> int:
    """The exit status of one git command, -1 where it could not run."""
    proc = _run(ctx, ["git", *args], 30.0, None)
    return proc.returncode if proc is not None else -1


def _gh_json(ctx: GitContext, args: list[str], deadline: float) -> Any:
    """What one `gh` call prints, as JSON; None where it fails, is logged out or is too slow."""
    proc = _run(ctx, ["gh", *args], _left(deadline), None)
    if proc is None or proc.returncode != 0:
        return None
    try:
        return json.loads(proc.stdout or "null")
    except ValueError:
        return None


def _run(ctx: GitContext, argv: list[str], timeout: float,
         given: str | None) -> subprocess.CompletedProcess | None:
    """`argv` in the tree, never prompting; None where it cannot start or outruns `timeout`."""
    if timeout <= 0:
        return None
    try:
        proc = subprocess.Popen(
            argv, cwd=str(ctx.worktree_root), stdin=subprocess.PIPE if given is not None else None,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8",
            errors="surrogateescape",
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"})
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        out, err = proc.communicate(given, timeout=timeout)
    except subprocess.TimeoutExpired:
        _stop(proc)
        return None
    return subprocess.CompletedProcess(argv, proc.returncode, out, err)


def _stop(proc: subprocess.Popen) -> None:
    """End a call that outran its time. SIGTERM first, which git answers by removing its lock
    files; `subprocess.run`'s SIGKILL left `<ref>.lock` or `packed-refs.lock` from a `git
    fetch` cut mid-update, and every fetch and push of the clone failed on it after. SIGKILL
    only past `_STOP_SECONDS`. Its pipes are closed, not read: a child it left may hold them."""
    proc.terminate()
    try:
        proc.wait(timeout=_STOP_SECONDS)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    for pipe in (proc.stdin, proc.stdout, proc.stderr):
        if pipe is not None:
            pipe.close()


def _left(deadline: float) -> float:
    """The seconds one network call may take: what is left of the shared budget, capped."""
    return min(_ONE_CALL_SECONDS, deadline - time.monotonic())
