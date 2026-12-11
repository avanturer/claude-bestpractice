"""What a merge's own diff and its own head say about it (decisions 0120, 0144).

The whole of what stands in a merge's way, for `gh pr merge`, the Stop gate's hand-off and the
founder's status line alike (`pullrequest.blockers`), read off git alone:

* the repository's suite passed on the very commit the merge takes: the Stop gate's own run or
  the pre-push hook's, on that commit's tree;
* the founder's `+merge` was said about this diff: a rebase or a base merge that changes no
  code keeps it (`patch_of`), a code change puts the merge to them again;
* a change to what decides green — CI workflows, Makefiles, test-runner configuration —
  merges on the founder's word, as a review finding does;
* a diff past `FULL_PATH_LOGIC_LINES` lines of logic, or one touching a risky path, merges
  once an `independent-reviewer`'s verdict names the diff as it stands (`VERDICT: <n> blocking
  on <id>`, the id its brief hands it; card 0102). After a review of the branch came back, a
  new reviewer reads only what changed since (`_since_the_last_review`, card 0036, decision
  0169): its SubagentStart brief hands it the delta and the earlier findings, unless the delta is
  past the line itself or reaches a risky place the earlier review did not read;
* the reviewer's last verdict about the diff as it stands, while blocking, stands in the way
  (`blocking_review`, listed by `pullrequest.blockers`), and so does one on a commit the merge
  takes: a later verdict of none naming the diff clears it, new code does not, and the founder's
  `+merge` after seeing it merges past it, as it does a review finding (#426);
* a migration that loses data — DROP, TRUNCATE, DELETE or UPDATE with no WHERE, in its forward
  half — merges on `+migration`.

Nothing else: a red record of another tree, an UNVERIFIED finish, GitHub's head and checks, the
branch behind its base, and the notes said after a merge stood in front of 50 merges in thirty
days and were right 3 times (decision 0144).

And one merge at a time per repository: a lane, a Tier B lease taken when a merge is allowed
and given back when its result arrives (`pr-opened`), so two sessions never both judge
against a trunk the other is about to move.

Every question git cannot answer here answers nothing: a gate that refuses on its
own failure refuses every merge of a repository it cannot read.
"""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from typing import Any

from . import config, hostos, projectfiles, redact, sqlscan, store, testcount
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

# How long a git call sent SIGTERM has to clean up before SIGKILL.
_STOP_SECONDS = 1.0

# Where the reviews of a branch are kept: the diffs (`patch_of`) a reviewer's brief named, and
# what each verdict said.
REVIEWS_DIR = "reviews"
REVIEWS_KEPT = 8
REVIEWER = "independent-reviewer"
# Each diff a reviewer was started or continued on, by its `patch_of`: the branch, the head and
# the reviewers' ids (card 0102). The verdicts, by agent and diff; a row with `NAMED` is one whose
# verdict named the diff, the only kind a merge counts clean.
STARTED = "started"
VERDICTS = "verdicts"
NAMED = "named"
# The line plugin/agents/independent-reviewer.md ends its reply with, bold or not, on a line of its
# own. Not its reply's last line: two of the four real replies on this machine put the files they
# read after it, as the harness asks every agent to. A draft quoted (`>`) or fenced, or a verdict
# named mid-sentence, is no verdict.
# The diff it read is named on the same line, `on <id>`: the first characters of `patch_of`.
_VERDICT = re.compile(r"(?i)[\s*_`]*VERDICT\b\W{0,6}(\d+)\s+blocking(?:[^\n]*?\bon\W{0,3}([0-9a-f]{8,40})\b)?")
# How much of a reviewer's reply is kept with its verdict, for the review after it: its findings
# open it, ranked by damage, so the head is what is kept, and a whole reply (~600 words, the
# replies measured ran 3.5-4k characters) fits. Its verdict lines are not: the next reviewer is
# told the count, and a verdict echoed in its own reply would be read as its own. A reply past it
# is kept cut and its row says so (`FINDINGS_CUT`): what the next reviewer never sees it cannot
# check, so after a blocking one it reads the whole diff again (`_findings_lost`).
FINDINGS_CHARS = 5_000
FINDINGS_CUT = "findings_cut"
# The most a reviewer's SubagentStart brief gives the review section. `subagent-brief` adds what
# the section takes to its own 7,000, and Claude Code keeps 10,000 characters of one hook's context
# (`hookio.MAX_ADDITIONAL_CONTEXT_CHARS`; past it the rest is a file the agent is pointed at), so
# this is all there is: of it `_HEADER_CHARS` for what was read and how to see what changed, the
# rest for the findings, and findings past that are handed as a file the section names.
REVIEW_BRIEF_CHARS = 3_000
_HEADER_CHARS = 1_000
# Of it, what the line naming the diff and the verdict that counts takes (`_named_line`): the
# tree's absolute path (an agent-* worktree's ran ~87 characters) and how a reviewer sent to
# another tree gets that tree's id (card 0168).
_NAMED_CHARS = 600
# Of `_Since.whole_because`, what the section says: each reason names up to three paths.
_BECAUSE_CHARS = 600
# How a reviewer's brief opens when a review of its branch came back before it: the definition
# (plugin/agents/independent-reviewer.md) says what each asks of it. Each is a fact about the
# branch; the definition holds the instruction.
DELTA_REVIEW = "Review only what changed since an earlier review"
WHOLE_REVIEW = "Review the whole diff again after an earlier review"
# What of one git call's command line `claude-bp diff-since` gives its file names: within the
# 32,767 characters Windows allows a command line, with room for the rest.
PATHS_CHARS = 16_000
_FENCE = re.compile(r"\s*(?:```|~~~)")

# How each item begins on a merge's list, which is how the refusal knows whose it is.
NOT_GREEN_AT_HEAD = "the suite has not passed on"
LANE_TAKEN = "another session is merging"
CODE_CHANGED = "the code changed since the founder's `+merge`"
UNREVIEWED = "no independent review of this diff"
DESTRUCTIVE = "a migration here loses data"

# Each of these the session clears with nothing asked of the founder: a run, a wait, a review.
_THE_SESSIONS = (NOT_GREEN_AT_HEAD, LANE_TAKEN, UNREVIEWED)

# What a tool writes whole, under a name of its own, and marks no other way (JSON and YAML open
# with no comment to say so): package managers' lock files, source maps, and Jest's and
# drizzle-kit's snapshots. What else a tool writes says so itself, in its header or in
# `.gitattributes` (`_generated`).
_TOOL_WRITTEN_NAMES = frozenset({"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "go.sum"})
_TOOL_WRITTEN_SUFFIXES = (".lock", ".lockb", ".map", ".snap", "_snapshot.json")
# What no line of runs, by its extension and wherever it lies: prose, data tables (JSON Lines
# among them), SVG images. A binary file changes no line git counts. `docs/` holds code too:
# fuddy's article tools. A `.json` there may be a record or a config: the repository says which.
_NOT_CODE_SUFFIXES = sqlscan.PROSE_SUFFIXES | {".csv", ".tsv", ".svg", ".jsonl", ".ndjson"}

# A file that says it is generated, in the comments that open it: Go's `// Code generated … DO
# NOT EDIT.`, `@generated` (Cargo, Poetry, Relay, Buck), and the `DO NOT EDIT` or `DO NOT
# MODIFY` of protoc, Dart's build_runner and most others. Upper case, as they write it: "do not
# edit this without …" in a hand-written file's comment is a note to a person.
_GENERATED_MARK = re.compile(r"@generated\b|\bDO NOT (?:EDIT|MODIFY)\b")
_COMMENT_LINE = re.compile(r"\s*(?:$|//|#|/\*|\*|--|<!--|;|\"\"\"|''')")
_HEADER_LINES = 40
# Or the repository says so in `.gitattributes`: GitHub's `linguist-generated`,
# `linguist-vendored` and `linguist-documentation` (a recorded answer kept under `docs/`, #520).
# One marked `-diff` needs no asking: git counts none of its lines.
_ATTRIBUTES = ("linguist-generated", "linguist-vendored", "linguist-documentation")
# The files a refusal over the short path may name an attribute for: a recorded answer's or a
# table's suffix, never a source file's, for the session acts on what a refusal says (decision
# 0014). The attribute named for 500 lines of `src/app.py` told it how to skip review for code.
_RECORD_SUFFIXES = (".json", ".xml", ".txt", ".csv", ".tsv", ".svg")
# Nor for a file at the repository's root or one these names call a config, wherever it is: a
# config decides behaviour, and the hint called a root `package.json` data (review of 4dd1b4ac).
_CONFIG_NAMES = ("package*.json", "tsconfig*.json", "*.config.json", "composer.json", "pom.xml",
                 "androidmanifest.xml", "app.json", "eas.json", "manifest.json", "settings*.json")
_CONFIG_DIRS = (".vscode",)
_LEFT_OUT = ("{names} {verb} data: a `.gitattributes` line marking such a file `linguist-documentation` "
             "or `linguist-generated` leaves it out, except from a pull request that adds the line "
             "while the same pull request changes the file it marks, which is reviewed all the same")
# What a refusal says of a pull request whose own `.gitattributes` change leaves out a file it changes.
_SELF_LEFT_OUT = "its `.gitattributes` change leaves out a file it changes"
# What it says where this git cannot tell: a git before 2.40 has no `check-attr --source`, and both
# reads would be of the tree checked out, so a change leaving out its own code would pass unseen.
_NOT_COMPARED = ("its `.gitattributes` change could not be compared with the trunk's: this git has "
                 "no `check-attr --source` (git 2.40 on)")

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
    """What `judge` found: `problems` hold the merge, and `migration_word` is the `+migration`
    it is allowed on, spent once it has run."""

    problems: list[str] = field(default_factory=list)
    migration_word: bool = False

    def held(self) -> dict[str, Any]:
        """What the held merge carries to `after_the_merge`."""
        return {"migration_word": self.migration_word}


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


def judge(ctx: GitContext, record: dict[str, Any], base: str, branch: str, session_id: str = "",
          transcript_path: str = "") -> Judged:
    """Everything the pull request of `branch` (its record `record`, merging into `base`) says
    against its merge now. Asked in the tree the merge runs in; `session_id` and
    `transcript_path` are the merging chat's, whose founder's words are read back first."""
    judged = Judged()
    diff = _diff_of(ctx, record, base, branch)
    if not diff.head:
        return judged
    green = not_green_at(ctx, branch, diff.head)
    if green:
        judged.problems.append(green)
    if diff.trunk:
        patch = patch_of(ctx, record, diff.head)
        _since_the_word(ctx, record, diff.head, patch, judged)
        _route(ctx, record, diff, branch, patch, judged)
        _founders_word_on(ctx, record, diff, session_id, transcript_path, judged)
    return judged


def _diff_of(ctx: GitContext, record: dict[str, Any], base: str, branch: str) -> _Diff:
    """The pull request's diff: from where its branch left the branch it merges into, to the
    commit the merge takes."""
    trunk = _trunk(ctx, record, base)
    head = head_of(ctx, record, branch)
    return _Diff(trunk, head, _numstat(ctx, [f"{trunk}...{head}"]) if trunk and head else {})


def _numstat(ctx: GitContext, spec: list[str]) -> dict[str, int]:
    """Each file `git diff <spec>` changes, with how many lines (0 for a binary one); {} where
    git cannot say."""
    listed = _git(ctx, ["diff", "--numstat", "--no-renames", *spec])
    changed: dict[str, int] = {}
    for line in (listed or "").splitlines():
        added, removed, path = (line.split("\t", 2) + ["", ""])[:3]
        if path:
            changed[path] = int(added) + int(removed) if added.isdigit() and removed.isdigit() else 0
    return changed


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
# The run.


def not_green_at(ctx: GitContext, branch: str, head: str,
                 what: str = "the commit this merge takes") -> str:
    """Why the repository's suite has not passed on the tree of `head`, the Stop gate's run or the
    pre-push hook's; "" where it has, or where there is no suite. What the Stop gate asks of a
    finish, a merge asks of the commit it takes, and `claude-bp-ship --pr` of the commit it opens
    with (`delivery.ready`), `what` saying which it is."""
    from . import evidence

    if not _has_a_suite(ctx):
        return ""
    tree = (_git(ctx, ["rev-parse", "--verify", "--quiet", f"{head}^{{tree}}"]) or "").strip()
    if not tree or evidence.suite_passed_on(ctx, tree, branch):
        return ""
    return (f"{NOT_GREEN_AT_HEAD} {head[:8]}, {what}: the session's next "
            "finish runs the suite, and so does `git push` where the pre-push hook is installed "
            "(`claude-bp-ci local` installs it). A run in the session's own shell is not one this "
            "plugin watched")


def _has_a_suite(ctx: GitContext) -> bool:
    """A repository with no suite has nothing to be green: no target the pre-push hook runs, no
    declared command, no runner found. Held for a run nothing can make, its merge would wait for
    good (0144). The targets are the hook's own (`ci.HOOK_TEMPLATE`): a green is recorded by it
    or by the Stop gate's run of the command, and by nothing else."""
    from . import config, suites

    makefile = ctx.worktree_root / "Makefile"
    if hostos.is_file(makefile) and any(line.startswith(("check-fast:", "check:")) for line in
                                  makefile.read_text(encoding="utf-8", errors="replace").splitlines()):
        return True
    cfg = config.load(ctx)
    return bool(cfg.test_command or suites.scoped(ctx, cfg))


# ---------------------------------------------------------------------------------------------
# The word against the diff.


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
    return sum(_logic_files(ctx, diff).values())


def _logic_files(ctx: GitContext, diff: _Diff) -> dict[str, int]:
    """Each changed file's lines that `logic_lines` counts, by path; a file it leaves out is not in it."""
    counted = {path: lines for path, lines in diff.changed.items()
               if lines and not testcount.a_test_path(path, ctx) and not _not_logic_by_name(path)}
    generated = _generated(ctx, diff, sorted(counted))
    return {path: lines for path, lines in counted.items() if path not in generated}


def _most_lines(files: dict[str, int]) -> str:
    """The three of `files` that gave the most lines, each with its count, most first."""
    top = sorted(files.items(), key=lambda item: (-item[1], item[0]))[:3]
    return ", ".join(f"{path} ({lines})" for path, lines in top)


def _left_out_hint(files: dict[str, int]) -> str:
    """`_LEFT_OUT` for those of the three of `files` with the most lines that are records
    (`_a_record`); "" where none of them is."""
    top = sorted(files.items(), key=lambda item: (-item[1], item[0]))[:3]
    data = [path for path, _lines in top if _a_record(path)]
    return _LEFT_OUT.format(names=", ".join(data), verb="is" if len(data) == 1 else "are") \
        if data else ""


def _its_own_markable(ctx: GitContext, diff: _Diff) -> list[str]:
    """The files of `diff` its own `.gitattributes` change could leave out of the lines of logic;
    none where it changes no `.gitattributes`."""
    if not any(path == ".gitattributes" or path.endswith("/.gitattributes") for path in diff.changed):
        return []
    return sorted(path for path, lines in diff.changed.items() if lines
                  and not testcount.a_test_path(path, ctx) and not _not_logic_by_name(path))


def _a_record(path: str) -> bool:
    """A data file by its suffix (`_RECORD_SUFFIXES`), below the repository's root, and no config
    by its name or folder (`_CONFIG_NAMES`, `_CONFIG_DIRS`)."""
    folders, _, name = path.lower().rpartition("/")
    return bool(folders) and name.endswith(_RECORD_SUFFIXES) \
        and not any(fnmatch.fnmatchcase(name, pattern) for pattern in _CONFIG_NAMES) \
        and not set(folders.split("/")) & set(_CONFIG_DIRS)


def _left_out_by_itself(ctx: GitContext, diff: _Diff) -> list[str]:
    """Why the pull request's own `.gitattributes` change takes the full path, as a refusal says it:
    the files it changes that the change leaves out of the lines of logic (marked at its head and
    not where it left the trunk), or that this git cannot compare the two. A pull request does not
    exempt itself from the review its lines would take."""
    paths = _its_own_markable(ctx, diff)
    if not paths:
        return []
    if not _attributes_at_a_revision(ctx):
        return [_NOT_COMPARED]
    left = (_git(ctx, ["merge-base", diff.trunk, diff.head]) or "").strip() or diff.trunk
    hidden = sorted(_by_attributes(ctx, diff.head, paths) - _by_attributes(ctx, left, paths))
    return [f"{_SELF_LEFT_OUT} ({', '.join(hidden[:3])})"] if hidden else []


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
    out = _git(ctx, [*asked[:2], f"--source={rev}", *asked[2:]], given=given) \
        if _attributes_at_a_revision(ctx) else None
    fields = (out if out is not None else _git(ctx, asked, given=given) or "").split("\0")
    return {path for path, value in zip(fields[0::3], fields[2::3]) if value in ("set", "true")}


def _attributes_at_a_revision(ctx: GitContext) -> bool:
    """Whether this git's `check-attr` takes `--source`, git 2.40 on; one that does not say its
    version is taken to lack it."""
    found = re.search(r"(\d+)\.(\d+)", _git(ctx, ["version"]) or "")
    return bool(found) and (int(found.group(1)), int(found.group(2))) >= (2, 40)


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


def _route(ctx: GitContext, record: dict[str, Any], diff: _Diff, branch: str, patch: str,
           judged: Judged) -> None:
    """A diff past the short path, or one that changes a test (`freeze.changed_tests`), needs a
    reviewer's verdict naming it as it stands: after a review of the branch came back, one of what
    changed since (`_since_the_last_review`)."""
    if patch and patch in _named(ctx, branch):
        return
    why = _why_the_full_path(ctx, diff, branch)
    if not why:
        return
    since = _since_the_last_review(ctx, record, branch, diff.head, patch)
    judged.problems.append(f"{UNREVIEWED}: {'; '.join(why)}. Such a change takes the full path: "
                           + _how_to_review(since, diff.head))


def _why_the_full_path(ctx: GitContext, diff: _Diff, branch: str) -> list[str]:
    """Each reason `diff` takes the full path, as a refusal says it; [] where it takes the short one."""
    files = _logic_files(ctx, diff)
    lines = sum(files.values())
    hint = _left_out_hint(files)
    why = [f"it changes {lines} lines of logic (the short path ends at "
           f"{FULL_PATH_LOGIC_LINES}), most in {_most_lines(files)}" + (f": {hint}" if hint else "")] \
        if lines > FULL_PATH_LOGIC_LINES else []
    why += [f"it touches {kind} ({', '.join(paths[:3])})"
            for kind, paths in risky_places(diff.changed, ctx).items()]
    why += _left_out_by_itself(ctx, diff)
    tests = _tests_changed(ctx, branch, diff.trunk, diff.head, diff.changed)[0]
    return why + ([f"it changes tests, which a reviewer reads at any size ({', '.join(list(tests)[:3])})"]
                  if tests else [])


def _how_to_review(since: _Since | None, head: str, blocking: dict[str, Any] | None = None) -> str:
    """What a refusal tells the session to do for the review it needs: the one place that
    words it (a test sweeps the plugin for another), so that no text asks for a whole review
    where what changed is enough. `since` is the review before (None where none came back);
    `blocking`, the blocking verdict row the session is told to fix first."""
    if blocking is not None:
        lost = _findings_lost(blocking)
        kept = f"it reads the whole diff again: {lost}" if lost else \
            "its brief hands it these findings and what changed since"
        return ("Fix them and spawn a new `independent-reviewer` in this pull request's tree on "
                f"the result: {kept}. Its `VERDICT: 0 blocking on <id>` "
                "naming the diff as it stands clears this; new code does not. Or show the founder "
                "what it found: their `+merge` after seeing this merges past it")
    if since is None:
        return ("spawn the `independent-reviewer` agent in this pull request's tree on its diff, "
                "act on what it finds, and merge. What counts is its `VERDICT: <n> blocking on "
                "<id>` naming the diff as it stands, the id its brief hands it; a commit that "
                "changes the code after it asks for another round, by a new reviewer")
    read = f"an `independent-reviewer` read {since.head[:8]} (`VERDICT: {since.blocking} blocking`)"
    if since.whole_because:
        return (f"{read}, but what changed since takes the whole diff again: "
                f"{since.whole_because}. Spawn a new `independent-reviewer` in this pull request's "
                "tree to read the whole diff again; its brief hands it the earlier findings, and its "
                "verdict naming the diff as it stands is what counts")
    return (f"{read}; only what changed since needs reading. Spawn a new "
            "`independent-reviewer` in this pull request's tree, prompted "
            f"\"Review what changed since {since.head[:8]}\": its brief hands "
            f"it the command that shows what changed from {since.head[:8]} to {head[:8]} in the pull "
            "request's own files, and the earlier findings, and its verdict naming the diff as it "
            "stands is what counts")


@dataclass
class _Since:
    """The newest review of a branch that came back, as the next review of it reads it: the
    commit it read, its count and kept findings, what changed since in the pull request's own
    files, why the next one reads the whole diff again ("" where what changed is enough), and the
    commit the trunk the pull request is measured from was at."""

    head: str
    blocking: int
    findings: str
    changed: dict[str, int]
    whole_because: str
    trunk: str


def _since_the_last_review(ctx: GitContext, record: dict[str, Any], branch: str, head: str,
                           patch: str) -> _Since | None:
    """What the newest review of `branch` whose verdict came back read, against the diff at
    `head` (`patch`). None where none came back, or it read this very diff (a rebase that
    changes no code keeps it, decision 0120).

    A review of D and one of what changed from D to D' together read D'; the second is told
    the first's findings, so after a blocking one it checks they were fixed. What changed is
    `git diff <its head> <head>` over the files the pull request changes at either head, so a
    base merge or a rebase brings in none of the trunk's own changes. The whole diff again where
    what changed is past `FULL_PATH_LOGIC_LINES` itself, where it reaches a risky kind of
    place the earlier diff did not, or where a blocking verdict's findings were not kept whole."""
    row, trunk = _newest_review(ctx, record, branch) if branch and patch else ({}, "")
    if not row or row.get("patch") == patch:
        return None
    then = str(row["head"])
    before = _numstat(ctx, [f"{trunk}...{then}"])
    files = sorted(set(before) | set(_numstat(ctx, [f"{trunk}...{head}"])))
    changed = _numstat(ctx, [then, head, "--", *files]) if files else {}
    blocking, findings = int(row.get("blocking") or 0), str(row.get("findings") or "")
    why = list(filter(None, [_findings_lost(row)]))
    return _Since(then, blocking, findings, changed,
                  "; ".join(why + _past_what_was_read(ctx, before, _Diff(then, head, changed))),
                  _commit_of(ctx, trunk))


def _commit_of(ctx: GitContext, ref: str) -> str:
    """The commit `ref` names now, so a command handed on is not moved by the ref moving; `ref`
    itself where git cannot say."""
    return (_git(ctx, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"]) or "").strip() or ref


def _findings_lost(row: dict[str, Any]) -> str:
    """Why the review after the blocking verdict `row` cannot check all its findings, "" where it
    can or there is none to check: the one test of it, for the refusal that asks for that review
    and the brief that starts it."""
    if not int(row.get("blocking") or 0):
        return ""
    if not row.get("findings"):
        return "its findings were not kept"
    if row.get(FINDINGS_CUT):
        return f"its findings were cut at {FINDINGS_CHARS:,} characters"
    return ""


def _newest_review(ctx: GitContext, record: dict[str, Any], branch: str) -> tuple[dict[str, Any], str]:
    """The newest verdict row of `branch` whose head git still has, and the trunk the pull
    request is measured from; ({}, "") where there is none or no trunk."""
    held = store.read_json(_reviews_file(ctx, branch), default={})
    rows = sorted(_kept(held, VERDICTS).values() if isinstance(held, dict) else [],
                  key=lambda row: float(row.get("at") or 0), reverse=True)
    trunk = _trunk(ctx, record, str(record.get("base") or "main")) if rows else ""
    found = next((row for row in rows if trunk and row.get("head") and _git(
        ctx, ["rev-parse", "--verify", "--quiet", f"{row['head']}^{{commit}}"])), None)
    return (found, trunk) if found else ({}, "")


def _past_what_was_read(ctx: GitContext, before: dict[str, int], delta: _Diff) -> list[str]:
    """Why `delta`, what changed since a review of the diff that changed `before`, needs the
    whole diff read again: past the short path itself, or into a risky kind of place the
    earlier diff did not touch. A fix inside an auth file the review read is no new kind."""
    lines = logic_lines(ctx, delta)
    earlier = risky_places(before, ctx)
    new = {kind: paths for kind, paths in risky_places(delta.changed, ctx).items()
           if kind not in earlier}
    return ([f"what changed since is {lines} lines of logic (the short path ends at "
             f"{FULL_PATH_LOGIC_LINES})"] if lines > FULL_PATH_LOGIC_LINES else []) \
        + [f"it now touches {kind} ({', '.join(paths[:3])}), which the earlier review did not "
           "read" for kind, paths in new.items()]


def _review_brief(since: _Since | None, findings_file: str = "") -> str:
    """What an `independent-reviewer` starting after `since` is told of it, within
    `REVIEW_BRIEF_CHARS`: the head the earlier review read, its count, how to see what changed
    since, and its findings, those past the room left named in `findings_file`, where
    `_hand_over_findings` wrote them. "" where none came back.

    Findings that do not fit and could not be written down take the whole diff again: a delta
    reviewer told of part of them is told the rest was read."""
    if since is None:
        return ""
    label = "\nThe earlier review's findings"
    room = REVIEW_BRIEF_CHARS - _HEADER_CHARS - _NAMED_CHARS - len(label) - 2
    because = since.whole_because or ("" if len(since.findings) <= room or findings_file
                                      else "its findings do not fit this brief")
    said = f"an `independent-reviewer` read this pull request's diff at {since.head} and came " \
        f"back `VERDICT: {since.blocking} blocking`"
    if because:
        cut = because if len(because) <= _BECAUSE_CHARS else because[:_BECAUSE_CHARS - 1] + "…"
        text = f"{WHOLE_REVIEW}: {said}. What changed since takes the whole diff again: {cut}."
    else:
        text = f"{DELTA_REVIEW}: {said}. What changed since, in {len(since.changed)} of the pull " \
            f"request's own files: `{_delta_command(since)}`."
    if not since.findings:
        return text
    if len(since.findings) <= room:
        return f"{text}{label}:\n{since.findings}"
    where = f"; all of them are in {findings_file}: read it before you start" if findings_file else ""
    total = f" of {len(since.findings):,} characters{where}"
    shown = max(0, room - len(f", the first {room:,}{total}"))
    return f"{text}{label}, the first {shown:,}{total}:\n{since.findings[:shown]}"


def _delta_command(since: _Since) -> str:
    """The command that shows what changed from `since.head` to HEAD in the files the pull
    request changes at either head, measured from the trunk's commit: the files are listed as it
    runs (`diff_since_paths`), not in the brief, so no count of them outgrows it (a list of ~120
    filled the whole brief and the fence cut it unsaid). One plain command, not git: Claude Code
    refused the compound git line it replaced, `{ git diff …; git diff …; } | xargs -0 git diff …`,
    as too complex to verify in an isolated agent's tree, ten times in three chats (card 0209)."""
    return f"claude-bp diff-since {since.head} --trunk {since.trunk}"


def diff_since_paths(ctx: GitContext, head: str, trunk: str) -> list[str] | None:
    """The files the pull request changes at `head` or at HEAD, each measured from `trunk`, in
    git's order: a base merge or a rebase brings in none of the trunk's own. None where git cannot
    say, a commit this clone does not have."""
    found: dict[str, None] = {}
    for tip in (head, "HEAD"):
        out = _git(ctx, ["diff", "--name-only", "-z", f"{trunk}...{tip}"])
        if out is None:
            return None
        found.update(dict.fromkeys(path for path in out.split("\0") if path))
    return list(found)


def diff_since_calls(head: str, paths: list[str]) -> list[list[str]]:
    """The git calls that diff `paths` from `head` to HEAD, their names split so no call's list
    passes `PATHS_CHARS`, as `xargs` split it before."""
    calls: list[list[str]] = []
    size = 0
    for path in paths:
        if not calls or size + len(path) + 1 > PATHS_CHARS:
            calls.append(["git", "--no-pager", "diff", head, "HEAD", "--"])
            size = 0
        calls[-1].append(path)
        size += len(path) + 1
    return calls


def _hand_over_findings(ctx: GitContext, branch: str, since: _Since | None) -> str:
    """Where the findings `since` kept are written whole for the reviewer starting after it,
    who is pointed there when they outgrow the brief; "" where there are none or the write
    failed. One file a branch, written again at each start: every reviewer of it reads the same
    newest verdict."""
    from . import evidence

    if since is None or not since.findings:
        return ""
    path = store.tier_b(ctx, REVIEWS_DIR, f"{evidence._record_name(branch)}.findings.md")
    try:
        store.ensure_dir(path.parent)
        store.atomic_write(path, since.findings + "\n")
    except OSError:
        return ""
    return str(path)


def note_a_review(ctx: GitContext, agent_type: str, agent_id: str = "") -> str:
    """Record that an `independent-reviewer` started in this tree on the diff its branch's pull
    request has now: under that diff's id, the branch, the head and the agent. Called at
    SubagentStart, the one event that names the agent's kind, a reviewer spawned from a script
    included.

    Returns what its brief opens with: the id of the diff, which its verdict names when it read
    that diff (`_named_line`), and after a review of the branch came back, what that one read and
    found, and whether this one reads only what changed since (`_review_brief`)."""
    if agent_type.rsplit(":", 1)[-1] != REVIEWER or not ctx.branch:
        return ""
    # At the tree's own HEAD, which is what the agent reads; the pushed copy may be behind it.
    record = _record_here(ctx)
    patch = patch_of(ctx, record, "HEAD")
    if not patch:
        return ""
    since = _since_the_last_review(ctx, record, ctx.branch, ctx.head, patch)
    brief = "\n\n".join(filter(None, (_named_line(patch, str(ctx.worktree_root)), _review_brief(
        since, _hand_over_findings(ctx, ctx.branch, since)))))
    tests = _tests_line(ctx, record, REVIEW_BRIEF_CHARS - len(brief) - 2)
    brief = "\n\n".join(filter(None, (brief, tests)))
    decided = _decisions_on(ctx, record, REVIEW_BRIEF_CHARS - len(brief) - 2)
    brief = "\n\n".join(filter(None, (brief, decided)))
    # Unrecorded, the agent starts all the same (`subagent-brief` fails open); its verdict then
    # names a diff no brief recorded and counts for nothing, which is one more round and nothing worse.
    note_the_diff(ctx, patch, agent_id)
    return brief


def note_the_diff(ctx: GitContext, patch: str, agent_id: str = "") -> bool:
    """Record `patch`, the diff at this tree's HEAD, as one a verdict may name: under its id in
    the reviews of this tree's branch, with the head and, where `agent_id` is given, the
    reviewer started on it. The one writer of `STARTED`: a reviewer's start (`note_a_review`)
    and `claude-bp diff-id`, run by a reviewer in the tree its task names, which is not the tree
    Claude Code started it in (card 0168). A row with no reviewer is no review. Whether it was
    written."""
    if not ctx.branch or not patch:
        return False
    try:
        with store.guarded_json(_reviews_file(ctx, ctx.branch), default={}) as box:
            held = box[0] if isinstance(box[0], dict) else {}
            started = _kept(held, STARTED)
            agents = [a for a in (started.pop(patch, {}).get("agents") or []) if a != agent_id]
            began = {"branch": ctx.branch, "head": ctx.head,
                     "agents": (agents + [agent_id] if agent_id else agents)[-REVIEWS_KEPT:]}
            box[0] = {**held, "branch": ctx.branch, "at": time.time(),
                      STARTED: _last({**started, patch: began})}
    except (store.LockTimeout, OSError):
        return False
    return True


def _named_line(patch: str, tree: str) -> str:
    """What a reviewer's brief says of the diff it is started on, within `_NAMED_CHARS`: whose
    diff it is, by the tree's path, since a reviewer whose task names another tree is started in
    this one all the same and took "this tree" for the one it was sent to (#495)."""
    return (f"The current diff of this tree: `{patch[:8]}`, the diff of {tree}. End with "
            f"`VERDICT: <n> blocking on {patch[:8]}` only where you read that diff. Sent to read "
            "another tree, run `claude-bp diff-id` in that tree and end with the id it prints "
            "instead. A review of a plan or a design names no id, and counts for no merge.")


def _tests_line(ctx: GitContext, record: dict[str, Any], room: int) -> str:
    """What a reviewer's brief says of the tests the diff at this tree's HEAD changes
    (`freeze.changed_tests`), within `room`: the question each change answers and the command
    that shows them, never their text. "" for none."""
    from . import freeze

    trunk = _trunk(ctx, record, str(record.get("base") or "main"))
    changed = _numstat(ctx, [f"{trunk}...HEAD"]) if trunk else {}
    changes, left = _tests_changed(ctx, ctx.branch, trunk, "HEAD", changed) if changed else ({}, "")
    if not changes:
        return ""
    head = (f"This diff changes {len(changes)} test file(s) or runner section(s). Of each change "
            "ask: is a test weakened — an assert loosened or gone, its parameters narrowed, a skip "
            "or xfail added, the project's own package mocked, a branch on `TESTING` or "
            "`PYTEST_CURRENT_TEST`? A weakened test is a blocking finding. The changes")
    items = list(changes.items())
    for kept in range(len(items), 0, -1):
        rest = f"; {len(items) - kept} more are among `git diff {left[:12]} HEAD`" \
            if kept < len(items) else ""
        text = f"{head}: `{freeze.changes_command(dict(items[:kept]), left)}`{rest}."
        if len(text) <= room:
            return text
    text = f"{head} are among `git diff {left[:12]} HEAD`."
    return text if len(text) <= room else ""


def _tests_changed(ctx: GitContext, branch: str, trunk: str, head: str,
                   changed: dict[str, int]) -> tuple[dict[str, tuple[str, bool]], str]:
    """(`freeze.changed_tests` of the diff from `trunk` to `head`, the merge-base it is read
    from); ({}, "") where git names no merge-base."""
    from . import freeze

    left = (_git(ctx, ["merge-base", trunk, head]) or "").strip() if trunk and head else ""
    return (freeze.changed_tests(ctx, branch, left, head, sorted(changed)) if left else {}), left


def _decisions_on(ctx: GitContext, record: dict[str, Any], room: int) -> str:
    """The number and title of each decision record whose `paths:` covers a file the pull request
    changes, within `room` characters; "" for none. The records left Claude Code's rules, which
    loaded every one beside its files into whoever read them (card 0101): the reviewer is the one
    a contradicted record is a finding for, so it is told which to read."""
    from . import knowledge

    trunk = _trunk(ctx, record, str(record.get("base") or "main"))
    listed = _git(ctx, ["diff", "--name-only", f"{trunk}...HEAD"]) if trunk else None
    rows = knowledge.covering(ctx, (listed or "").splitlines())
    if not rows:
        return ""
    head = (f"Decision records whose `paths:` cover a file this diff changes, in "
            f"`{knowledge.DECISIONS_DIR}/`: read each before you judge")
    lines = [f"- [{number}] {title}" for number, title, _paths in rows]
    for kept in range(len(lines), -1, -1):
        rest = [f"- and {len(lines) - kept} more"] if kept < len(lines) else []
        text = "\n".join([head, *lines[:kept], *rest])
        if len(text) <= room:
            return text
    return ""


def _record_here(ctx: GitContext) -> dict[str, Any]:
    """The open pull request of the branch this tree has checked out, or one into the trunk as
    a pull request of it would be: what its diff is measured against."""
    from . import pullrequest
    from .gitctx import trunk

    return next((row for row in pullrequest.outstanding(ctx)
                 if pullrequest.local_branch(row) == ctx.branch),
                {"branch": ctx.branch, "base": trunk(ctx).name or "main"})


def _named(ctx: GitContext, branch: str) -> set[str]:
    """The diffs of `branch` a reviewer's verdict named (card 0102). A start is no review: a plan
    reviewer started in the tree read no diff, and one whose reply never came read nothing known."""
    held = store.read_json(_reviews_file(ctx, branch), default={})
    rows = _kept(held, VERDICTS).values() if isinstance(held, dict) else []
    return {str(row.get("patch")) for row in rows if row.get(NAMED)}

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
    return _verdict_line(text)[0]


def _verdict_line(text: str) -> tuple[int | None, str]:
    """The count of a reply's last verdict line and the diff id it names, lowercase; "" for none."""
    found, named, fenced = None, "", False
    for line in (text or "").splitlines():
        if _FENCE.match(line):
            fenced = not fenced
            continue
        verdict = None if fenced else _VERDICT.match(line)
        if verdict:
            found, named = int(verdict.group(1)), (verdict.group(2) or "").lower()
    return found, named


def heard_a_review(ctx: GitContext, agent_id: str, reply: str, at: float = 0.0) -> bool:
    """Record the verdict of the `independent-reviewer` `agent_id`, which came back at `at`
    (now, where 0) with `reply`, against the diff it names. Whether that is new.

    Only a verdict naming a diff a reviewer's brief handed out counts (card 0102): the branch is
    the one that diff was started on, wherever the reply is heard or the reviewer was started. A
    plan or design review names none, and is nothing here. Heard twice, from its result and again
    from the transcript, it is recorded once; each verdict is its own row, by agent and diff."""
    blocking, named = _verdict_line(reply)
    if blocking is None or not named or not agent_id:
        return False
    branch, patch, began = _diff_named(ctx, named)
    if not patch:
        return False
    row: dict[str, Any] = {"agent": agent_id, "patch": patch, "head": str(began.get("head") or ""),
                           "blocking": blocking, "at": at or time.time(), NAMED: named}
    findings = _findings_in(reply)
    row["findings"] = findings[:FINDINGS_CHARS]
    if len(findings) > FINDINGS_CHARS:
        row[FINDINGS_CUT] = True
    return _kept_as_new(ctx, branch, f"{agent_id} {patch}", row)


def _kept_as_new(ctx: GitContext, branch: str, key: str, row: dict[str, Any]) -> bool:
    """Keep the verdict `row` under `key` in `branch`'s reviews, unless the row there says the
    same count or is newer. Whether it was kept."""
    try:
        with store.guarded_json(_reviews_file(ctx, branch), default={}) as box:
            held = box[0] if isinstance(box[0], dict) else {}
            rows = _kept(held, VERDICTS)
            was = rows.get(key) or {}
            new = was.get("blocking") != row["blocking"] and float(was.get("at") or 0) <= row["at"]
            if new:
                rows.pop(key, None)
                box[0] = {**held, "branch": branch, VERDICTS: _last({**rows, key: row})}
    except (store.LockTimeout, OSError):
        return False
    return new


def _findings_in(reply: str) -> str:
    """What of a reviewer's reply the review after it is handed: the reply without its verdict
    lines, credentials scrubbed, whole; `heard_a_review` keeps up to `FINDINGS_CHARS` of it."""
    kept = [line for line in redact.strip_control(reply).splitlines() if not _VERDICT.match(line)]
    return redact.scrub("\n".join(kept).strip())


def _diff_named(ctx: GitContext, named: str) -> tuple[str, str, dict[str, Any]]:
    """The branch and whole id of the diff whose first characters a verdict named, and what its
    start recorded (the head); ("", "", {}) where no reviewer's brief handed it out."""
    folder = store.tier_b(ctx, REVIEWS_DIR)
    for path in sorted(folder.glob("*.json")) if hostos.is_dir(folder) else []:
        held = store.read_json(path, default={})
        for patch, began in _kept(held, STARTED).items() if isinstance(held, dict) else []:
            if patch.startswith(named) and began.get("branch"):
                return str(began["branch"]), patch, began
    return "", "", {}


def _reviewers(ctx: GitContext) -> frozenset[str]:
    """The ids of every `independent-reviewer` a brief here was handed to."""
    folder = store.tier_b(ctx, REVIEWS_DIR)
    found: set[str] = set()
    for path in sorted(folder.glob("*.json")) if hostos.is_dir(folder) else []:
        held = store.read_json(path, default={})
        for began in _kept(held, STARTED).values() if isinstance(held, dict) else []:
            found.update(str(agent) for agent in began.get("agents") or [])
    return frozenset(found)


def hear_the_reviews(ctx: GitContext, transcript_path: str) -> int:
    """Record every `independent-reviewer` verdict the chat's transcript holds that no hook
    recorded, each under the branch whose diff it names: a reviewer sent to the background, or
    spawned from a script, replies in a task notification, which no hook is handed."""
    from . import subagents

    # Wherever the merge or the Stop runs: each reply is filed under the branch it reviewed.
    folder = store.tier_b(ctx, REVIEWS_DIR)
    if not transcript_path or not hostos.is_dir(folder) or not any(folder.glob("*.json")):
        return 0
    return sum(heard_a_review(ctx, agent, reply, at)
               for agent, reply, at in subagents.came_back(transcript_path, REVIEWER, _reviewers(ctx)))


def blocking_review(ctx: GitContext, record: dict[str, Any], branch: str) -> list[str]:
    """The reviewer's verdict on `branch`'s pull request (its record `record`) while it blocks,
    as one item of its blockers; none where it does not.

    The newest verdict about the diff the merge takes (`_about`): a blocking one holds until a
    verdict of none naming the diff, a clean one heard later on a commit between it and the merge
    (`_releases`), or the founder's word; a fix committed after it is new code no reviewer has read."""
    from . import pullrequest

    held = store.read_json(_reviews_file(ctx, branch), default={}) if branch else {}
    verdicts = list(_kept(held, VERDICTS).values()) if isinstance(held, dict) else []
    head = head_of(ctx, record, branch) if verdicts else ""
    patch = patch_of(ctx, record, head) if head else ""
    about = [row for row in verdicts if _about(ctx, row, head, patch)]
    latest = max(about, key=lambda row: float(row.get("at") or 0), default=None)
    if latest is None or not _holds(ctx, latest, verdicts, head):
        return []
    return [f"{pullrequest.REVIEW_BLOCKING}{int(latest['blocking'])} blocking issue(s) in the "
            f"diff it read ({str(latest.get('patch'))[:8]}). "
            + _how_to_review(None, head, blocking=latest)]


def _holds(ctx: GitContext, latest: dict[str, Any], verdicts: list[dict[str, Any]], head: str) -> bool:
    """Does `latest`, the newest verdict about the merge of `head`, block it? A blocking one does
    until a clean one among `verdicts` releases it."""
    return int(latest.get("blocking") or 0) > 0 and not any(
        _releases(ctx, row, latest, head) for row in verdicts)


def _releases(ctx: GitContext, row: dict[str, Any], blocking: dict[str, Any], head: str) -> bool:
    """Does the clean verdict `row` release the `blocking` one at the merge of `head` (card 0208)?
    Only one naming its diff, heard after it, on its commit or one that takes it, and on `head` or a
    commit `head` takes: the merge takes the fix it read. What came after it is `_route`'s."""
    then, now = str(blocking.get("head") or ""), str(row.get("head") or "")
    return (int(row.get("blocking") or 0) <= 0 and bool(row.get(NAMED))
            and float(row.get("at") or 0) > float(blocking.get("at") or 0)
            and _takes(ctx, then, now) and _takes(ctx, now, head))


def _takes(ctx: GitContext, then: str, head: str) -> bool:
    """Is `then` the commit `head` or one `head` takes?"""
    return bool(head and then) and (then == head or _code(ctx, ["merge-base", "--is-ancestor", then, head]) == 0)


def _about(ctx: GitContext, row: dict[str, Any], head: str, patch: str) -> bool:
    """Is the verdict `row` about the diff at `head` (`patch`)? A clean one only where it named
    this very diff (a rebase keeps it): one on a later commit the merge does not take, or a late
    one on an earlier commit, clears nothing (#465 review). A blocking one also on a commit the
    merge takes or that takes it, so a fix is held until a verdict names it; one kept before card
    0102 named no diff, and counts only while blocking."""
    if int(row.get("blocking") or 0) <= 0:
        return bool(row.get(NAMED) and patch and row.get("patch") == patch)
    if patch and row.get("patch") == patch:
        return True
    return _in_line(ctx, str(row.get("head") or ""), head)


def _in_line(ctx: GitContext, then: str, head: str) -> bool:
    """Is one of the commits `then` and `head` the other or taken by it?"""
    return bool(head and then) and (then == head or any(
        _code(ctx, ["merge-base", "--is-ancestor", *pair]) == 0 for pair in ((head, then), (then, head))))

# ---------------------------------------------------------------------------------------------
# What only the founder decides: what green means, and data a migration loses.


def _founders_word_on(ctx: GitContext, record: dict[str, Any], diff: _Diff, session_id: str,
                      transcript_path: str, judged: Judged) -> None:
    """The items of this diff that wait on the founder, without those they have decided. Their
    word may be in the transcript and nowhere else, so it is read back first."""
    from . import founder

    ci_files = sorted(path for path in diff.changed if decides_green(path))
    losing = _losing_migrations(ctx, diff)
    if ci_files or losing:
        founder.catch_up(ctx, session_id, transcript_path)
    if ci_files:
        _what_decides_green(ctx, record, ci_files, judged)
    if losing:
        _losing_data(ctx, losing, session_id, judged)


def _what_decides_green(ctx: GitContext, record: dict[str, Any], ci_files: list[str],
                        judged: Judged) -> None:
    """The change to `ci_files`, on the list until the founder's word after seeing it."""
    from . import pullrequest

    item = (f"{pullrequest.DECIDES_GREEN}{', '.join(ci_files[:6])} — the files that say what a "
            "green run is. A change to them merges on the founder's word: their `+merge` sent "
            "after seeing this takes it off this pull request's list")
    if item not in (_current(ctx, record).get(pullrequest.FINDINGS_ACCEPTED) or []):
        judged.problems.append(item)


def _losing_data(ctx: GitContext, losing: list[str], session_id: str, judged: Judged) -> None:
    """The migrations that lose data, allowed on `+migration` and on the list without it: the
    `+migration` of the chat `session_id` is, never another chat's, and nobody's for no chat
    (decision 0201). The Stop's list and the merge gate ask with that chat, so they agree."""
    from . import founder

    chat = founder.chat_of(ctx, session_id) if session_id else ""
    if config.holds_word(ctx, config.APPROVE_MIGRATION, chat):
        judged.migration_word = True
    else:
        judged.problems.append(
            f"{DESTRUCTIVE}: {', '.join(losing[:6])} — a DROP, a TRUNCATE, or a DELETE or UPDATE "
            "with no WHERE, in its forward half. The tests pass either way and the loss shows "
            "only in production. Show the founder the statement and what it loses; when they "
            "accept it they say `+migration`, which allows this merge once")


def _losing_migrations(ctx: GitContext, diff: _Diff) -> list[str]:
    """The migrations of the diff that lose data: what each file finds at the head that it did
    not where the branch left its base."""
    left = (_git(ctx, ["merge-base", diff.trunk, diff.head]) or "").strip() or diff.trunk
    return [path for path in sorted(diff.changed) if projectfiles.is_migration_path(path)
            and {found.kind for found in sqlscan.added(_text_at(ctx, left, path),
                                                       _text_at(ctx, diff.head, path), path)}
            & {sqlscan.SCHEMA, sqlscan.ROWS}]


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


def after_the_merge(ctx: GitContext, merge: dict[str, Any]) -> None:
    """Once a merge has run: give its lane back, and spend the `+migration` it was allowed on."""
    _give_back_the_lane(ctx, str(merge.get("session") or ""))
    held = merge.get("mergecheck") if isinstance(merge.get("mergecheck"), dict) else {}
    if held.get("migration_word"):
        from . import founder

        config.spend_word(ctx, config.APPROVE_MIGRATION,
                          founder.chat_of(ctx, str(merge.get("session") or "")))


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
