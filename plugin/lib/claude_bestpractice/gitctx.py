"""Git context resolution.

The harness is the source of truth for worktree existence; this module only reads.
Never shells out to anything that mutates the repository: the one thing it writes is a
session's baseline, as loose objects no ref points at — never a ref, the index or a file.

Worktrees share a git common directory. That property is what makes cross-session
coordination possible at all, so `common_dir` is the anchor for every shared path.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import hostos


class GitError(RuntimeError):
    """Raised when a git invocation fails or the cwd is not a repository."""


def quiet_env() -> dict[str, str]:
    """The environment of a git process this plugin starts to read a tree.

    `git status` refreshes the index as it reads and writes it back under `index.lock`: measured
    on git 2.43, a plain status over touched files rewrote `.git/index`, and one with
    `GIT_OPTIONAL_LOCKS=0` left it as it was. A gate, or the founder's board once a minute, read
    the tree while a session committed in it, and the commit failed on the lock it held.
    """
    return {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}


def _run(args: list[str], cwd: Path | str, check: bool = True) -> str:
    if not all(hostos.nameable(arg) for arg in args):
        # A tool's path or a shell word no file can have, a NUL or a lone surrogate in it:
        # `subprocess` raises on it inside a gate that fails closed (#452). Git would find nothing.
        if check:
            raise GitError(f"git {args[0] if args else ''}: an argument no file can be named")
        return ""
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=quiet_env(),
        capture_output=True,
        # NOT text=True. That decodes as strict UTF-8, and a filename is a byte string
        # on POSIX, not text — one file named in latin-1 anywhere in the repository made
        # `git diff --name-only` raise UnicodeDecodeError inside the fail-closed Stop
        # gate. Every finish was then refused, identically, forever, with a message about
        # a codec; no config setting escaped it and no amount of re-running helped.
        #
        # surrogateescape, not replace: it round-trips. The undecodable bytes come back
        # as lone surrogates, and because Python's own filesystem encoding uses the same
        # error handler, `open()` and `Path.stat()` on that string reach the real file.
        # `replace` would substitute U+FFFD and every downstream path check would read
        # the file as deleted — which is how a failing suite passed the gate once already.
        encoding="utf-8",
        errors="surrogateescape",
        timeout=30,
    )
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def _status(args: list[str], cwd: Path | str) -> tuple[int, str]:
    """A git call whose FAILURE is data: (exit status, stdout).

    `_run(check=False)` answers "" for a command that failed and for one that found
    nothing, and those are opposite facts about a diff — one means no change, the other
    means the question could not be asked.
    """
    proc = subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True,
        encoding="utf-8", errors="surrogateescape", timeout=30,
    )
    return proc.returncode, proc.stdout.strip()


@dataclass(frozen=True)
class GitContext:
    """Everything about the repository a gate needs, resolved once.

    worktree_root
        Top level of *this* checkout. Differs per worktree.
    common_dir
        Shared `.git` directory. Identical across every worktree of one clone, which
        is why Tier B lives under it: shared by siblings, invisible to git, dies with
        the clone.
    head
        Commit SHA at resolution time. Empty string on an unborn branch, which is a
        legitimate state for a fresh repository and must not raise.
    """

    worktree_root: Path
    common_dir: Path
    head: str
    branch: str
    is_worktree: bool

    @property
    def repo_key(self) -> str:
        """Stable identity for this clone, shared by all its worktrees."""
        return hostos.resolve(self.common_dir).as_posix()

    @property
    def repo_name(self) -> str:
        """What to call this repository, identically from every one of its worktrees.

        The worktree directory name is the wrong answer and was the one being printed:
        one repository showed up as `fuddy` in the main checkout and `fuddy-envfix` in a
        worktree, reading as two repositories in a product whose whole stated scene is
        three to eight worktrees of one. The state was correctly shared the whole time —
        only the label lied.

        Derived from the common dir, which every worktree of a clone agrees on.
        """
        common = hostos.resolve(self.common_dir)
        if common.name == ".git":
            return common.parent.name
        # A bare clone, or `--separate-git-dir`: the directory is `fuddy.git` itself.
        return common.name[:-4] if common.name.endswith(".git") else common.name


def resolve(cwd: Path | str | None = None) -> GitContext:
    cwd = Path(cwd or os.getcwd())
    if not hostos.exists(cwd):
        raise GitError(f"cwd does not exist: {cwd}")
    try:
        worktree_root = Path(_run(["rev-parse", "--show-toplevel"], cwd))
    except GitError as exc:
        raise GitError(f"not inside a git repository: {cwd}") from exc

    # Joined to the directory git was ASKED FROM, never to the top level. `--git-common-dir`
    # answers relative to the current directory, and `--show-toplevel` answers absolutely,
    # so joining one to the other only agrees while the two are the same directory. From
    # the repository root they are, which is why this stood for fifty releases; one `cd`
    # into a subdirectory and the answer walked out of the repository by exactly the depth
    # of that subdirectory. `cd backend/src/fuddy/merge` in a repository at
    # `/home/<user>/dev/fuddy` resolved the common dir to `/home/.git` — four levels up —
    # and the shell `cd` persists, so every later call resolved it there too (#187).
    #
    # Both harms come from this one line, and the quiet one is worse. Where that path is
    # unwritable the gate raised PermissionError and, being fail-closed, refused every
    # tool call for the rest of the session — with no way back, because the `cd` that
    # would fix it is itself a refused Bash call. Where it happens to be writable nothing
    # fails at all: Tier B moves to a directory no sibling session reads, so the board,
    # the leases and the observed test runs are written to a second store that looks
    # exactly like an empty repository. `is_worktree` flips too — it compares these two
    # paths — so a main checkout starts reporting itself as a worktree.
    common = Path(_run(["rev-parse", "--git-common-dir"], cwd))
    if not common.is_absolute():
        common = hostos.resolve(cwd / common)

    # The same anchor, though nothing can reach the difference today: `--git-dir` answers
    # relatively only when the current directory IS the top level, and there the two
    # anchors are the same directory. Verified against git rather than assumed — from any
    # subdirectory, and from a worktree at any depth, it answers absolutely. Corrected
    # anyway, because leaving one join measured from the wrong place is leaving the next
    # person to rediscover which of the two was the safe one.
    git_dir = Path(_run(["rev-parse", "--git-dir"], cwd))
    if not git_dir.is_absolute():
        git_dir = hostos.resolve(cwd / git_dir)

    # An unborn branch has no HEAD commit. That is normal for a fresh repo.
    # `--verify` is what makes an unborn branch return nothing instead of echoing back
    # the literal string "HEAD". Without it every "has this repo any history?" test read
    # true in a repository with zero commits, and the docstring above was simply false.
    head = _run(["rev-parse", "--verify", "--quiet", "HEAD"], cwd, check=False)
    branch = _run(["rev-parse", "--abbrev-ref", "HEAD"], cwd, check=False) or "HEAD"

    return GitContext(
        worktree_root=hostos.resolve(worktree_root),
        common_dir=common,
        head=head,
        branch=branch,
        is_worktree=hostos.resolve(git_dir) != hostos.resolve(common),
    )


def authored_floor(ctx: GitContext, since: str) -> str:
    """`since`, raised past work that arrived from elsewhere rather than from this session.

    A fast-forward is not an edit. `git pull --ff-only` moved a local trunk past eighteen
    commits other sessions had already merged, and every file in them was reported as this
    session's scope drift — with "revert what is out of scope" as the advice, which
    followed literally means rewinding other people's merged work. A gate whose remedy is
    destructive on its own false positive is worse than no gate (#71).

    Elsewhere is any remote branch but this branch's own (decision 0030). The trunk was the
    only one asked, so a session that fast-forwarded onto another pull request's branch to
    build on it had every file of that branch read as its own, and a stub in one of them
    refused its finish as "introduced in this turn" (#258).

    The floor is the commit this session's own commits stand on — the ones no other remote
    branch carries — and it rises ONLY past where the session started, so a session that
    branched long before it began still has its own work measured from its own baseline
    rather than from the branch point.
    """
    start = start_of(ctx, since)
    arrived = _arrived_from(ctx)
    stands_on = _stands_on(ctx, start, arrived) if start and ctx.head and arrived else []
    # An ancestor test, not a comparison: the floor rises only past where this session
    # started. Asked of the commit HEAD stood on, never of the baseline itself. A tree dirty
    # at session start has a `git stash create` commit for a baseline, which is on no branch
    # and so the ancestor of nothing: the floor never rose, and a main checkout that only
    # fast-forwarded over ninety-four merged commits had every file in them read as this
    # session's work — stubs "introduced in this turn" included (#255).
    rising = [commit for commit in dict.fromkeys(stands_on)
              if commit != start and is_ancestor(ctx, start, commit)]
    # A snapshot set on an older floor (`sessions.adopt`) is measured from that floor: its own
    # tree already holds the commits the session made between the floor and its adoption.
    return _highest(ctx, start, rising) or (since if _taken_on(ctx, since, start) == start
                                            else start)


def _stands_on(ctx: GitContext, start: str, arrived: list[str]) -> list[str]:
    """The commits this session's own commits stand on: HEAD itself when it made none.

    Its own are what HEAD carries since `start` that none of `arrived` carries, and what they
    stand on are the `-` lines of the same walk. One walk, however many branches the remote
    holds, because this runs twice in every Stop. Empty when git cannot say.

    `--ignore-missing`, because a sibling's `git fetch --prune` can delete a remote branch
    between listing it and walking it, and one name git no longer knows would otherwise fail
    the walk and take the trunk's step with it.
    """
    proc = subprocess.run(
        ["git", "rev-list", "--ignore-missing", "--boundary", "HEAD", f"^{start}", "--stdin"],
        input="".join(f"^{ref}\n" for ref in arrived),
        cwd=str(ctx.worktree_root), capture_output=True,
        encoding="utf-8", errors="surrogateescape", timeout=60,
    )
    if proc.returncode != 0:
        return []
    listed = proc.stdout.split()
    stands_on = [line[1:] for line in listed if line.startswith("-")]
    return stands_on if len(stands_on) < len(listed) else [ctx.head]


def _arrived_from(ctx: GitContext) -> list[str]:
    """The remote branches whose commits are somebody else's work when this branch carries them.

    Every one but this branch's own remote copy, the one of the same name, which is where the
    session's own work goes when it is pushed: counted as arrived, a session's commits left
    its diff the moment it pushed them, and every gate that reads the diff stopped seeing
    them. That is the widening #258 was left open over.

    The same name, never the configured upstream. A branch cut from a remote branch tracks
    that branch, so `git checkout -b mine origin/theirs` — the ordinary way to build on
    another pull request — would make theirs the session's own, and a branch cut from
    `origin/main` would make the trunk its own.

    The trunk is never its own, even when it is the branch checked out. Work lands there by
    being pushed and pulled, which is what "somebody else's, already merged" means; the LOCAL
    trunk is the branch a session on it commits to. With no branch checked out nothing names a
    remote copy as the session's own, so the trunk is the only one asked, as it was before.

    Local branches are never asked. `git branch backup` before a risky rebase would otherwise
    make the session's whole history somebody else's.
    """
    root = ctx.worktree_root
    remote = _run(["for-each-ref", "--format=%(refname)", "refs/remotes"], root, check=False).split()
    if not remote:
        return []
    trunk_name = trunk(ctx).name
    names = _run(["remote"], root, check=False).split()
    branch = "" if ctx.branch in ("", "HEAD") else ctx.branch
    if not branch:
        return [ref for ref in remote if trunk_name and ref in _copies(names, trunk_name)]
    own = set() if branch == trunk_name else _copies(names, branch)
    return [ref for ref in remote if ref not in own]


def _copies(remotes: list[str], branch: str) -> set[str]:
    """The remote-tracking refs a branch of this name has, one per remote."""
    return {f"refs/remotes/{name}/{branch}" for name in remotes}


def _highest(ctx: GitContext, start: str, commits: list[str]) -> str:
    """The one commit of `commits` that every other one is an ancestor of; "" for none.

    Two lines of somebody else's work joined by a merge, neither inside the other, have no
    such commit, and one floor can step over only one of them. It steps over the longer, so
    the diff carries as little of anyone else's work as a single floor can.
    """
    if len(commits) < 2:
        return commits[0] if commits else ""
    tips = _run(["merge-base", "--independent", *commits], ctx.worktree_root, check=False).split()
    if len(tips) < 2:
        return tips[0] if tips else ""
    return max(tips, key=lambda tip: _count(ctx, f"{start}..{tip}"))


def _count(ctx: GitContext, revisions: str) -> int:
    """How many commits `git rev-list` lists for `revisions`; 0 when it cannot say."""
    said = _run(["rev-list", "--count", revisions], ctx.worktree_root, check=False)
    return int(said) if said.isdigit() else 0


def start_of(ctx: GitContext, since: str) -> str:
    """The commit HEAD stood on when the baseline `since` was taken.

    `since` itself, unless it is the commit `git stash create` makes of a dirty tree: that
    one's first parent is HEAD at the time and its second the index, filed as `index on …`.
    Read off the commit, so every baseline already recorded is understood as it is.
    """
    parents = _run(["rev-list", "--parents", "-n", "1", since], ctx.worktree_root,
                   check=False).split()
    if len(parents) < 3:
        return since
    index = _run(["log", "-1", "--format=%s", parents[2]], ctx.worktree_root, check=False)
    return parents[1] if index.startswith("index on ") else since


def _taken_on(ctx: GitContext, since: str, start: str) -> str:
    """The commit HEAD stood on when the baseline `since` was taken: `start` (`start_of`), but
    for a snapshot `sessions.adopt` set on an older floor, whose index commit's parent says it."""
    if start == since:
        return since
    return _run(["rev-parse", "--verify", "--quiet", f"{since}^2^1"], ctx.worktree_root,
                check=False) or start


def _carried_from_the_start(ctx: GitContext, since: str, floor: str) -> set[str]:
    """Paths the tree was already carrying at session start, untouched by it since.

    Only asked once the floor has risen past a dirty start. The baseline then no longer
    subtracts what was dirty when the session began, so it is subtracted here: a path whose
    content is still what the baseline recorded, and that upstream left alone, is the tree
    the session was handed — in a main checkout shared by several sessions, someone else's.
    """
    start = since if floor == since else start_of(ctx, since)
    if start == since:
        return set()
    quiet = ["-c", "core.quotePath=false"]
    code_mine, mine = _status(quiet + ["diff", "--name-only", since], ctx.worktree_root)
    code_theirs, theirs = _status(quiet + ["diff", "--name-only", start, floor],
                                  ctx.worktree_root)
    if code_mine or code_theirs:
        return set()
    dirty_then = _status(quiet + ["diff", "--name-only", _taken_on(ctx, since, start), since],
                         ctx.worktree_root)[1]
    return set(dirty_then.splitlines()) - set(mine.splitlines()) - set(theirs.splitlines())


def changed_files(ctx: GitContext, since: str | None = None) -> list[str]:
    """Repo-relative paths changed since `since`, or uncommitted if `since` is None.

    Includes untracked files: an agent that creates a file and never stages it has
    still changed the working tree, and the scope-drift check must see it.
    """
    # -c core.quotePath=false, or git C-quotes any path outside ASCII: `src/é.py` comes
    # back as `"src/\303\251.py"`, which then matches no file on disk. Every downstream
    # check reads that as "deleted" and stops applying — so a failing suite passed the
    # gate purely because a filename had an accent in it. An ASCII control proved the
    # quoting was the cause rather than the test.
    quiet = ["-c", "core.quotePath=false"]
    out: set[str] = set()
    measured = False
    if since:
        floor = authored_floor(ctx, since)
        # The baseline against the WORKING TREE, in one diff: `floor..HEAD` answered for
        # the commits and the uncommitted scans below answered for everything else in the
        # tree — including files that were already dirty when the session started and have
        # not been touched since. In a main checkout shared by three to eight sessions that
        # is somebody else's work, and it was being counted as this session's: 335 files
        # it had never opened, with a scope-drift refusal and a demand for a card over them
        # (#213). The baseline commit already carries the dirty tree as it stood at session
        # start (`stash_baseline`), so diffing against it says what THIS session changed.
        code, diff = _status(quiet + ["diff", "--name-only", floor], ctx.worktree_root)
        measured = code == 0
        out.update(p for p in diff.splitlines() if p)
        out -= _carried_from_the_start(ctx, since, floor)

    # The baseline is a `git stash create` commit, and git prunes unreachable objects: a
    # baseline it can no longer resolve answers nothing at all. Falling through to the
    # working-tree scans is what keeps a session whose baseline has been collected visible
    # to every gate — the alternative is a diff that comes back empty and a Stop that
    # certifies a turn it never looked at.
    if not measured:
        for args in (["diff", "--name-only", "HEAD"], ["diff", "--name-only", "--cached"]):
            out.update(
                p for p in _run(quiet + args, ctx.worktree_root, check=False).splitlines() if p
            )

    untracked = _run(
        quiet + ["ls-files", "--others", "--exclude-standard"], ctx.worktree_root, check=False
    )
    already = _untracked_at(ctx, since) if measured else {}
    for rel in untracked.splitlines():
        # An untracked file that was already sitting there, byte for byte, when this
        # session started is not this session's change — it is whatever the tree happened
        # to be carrying, which in a shared main checkout is another session's work (#213).
        if rel and already.get(rel) != blob_sha(ctx, rel):
            out.add(rel)
    return sorted(out)


def brought_in(ctx: GitContext, since: str, branches: set[str]) -> set[str]:
    """Paths a merge or a cherry-pick brought into the tree since `since` that the session has
    not written since: somebody else's work, though `changed_files` lists it (card 0133).

    The floor rises past what a REMOTE branch carries only (decision 0030), so an implementer's
    branch merged or picked locally, the integration decisions 0173 and 0178 prescribe, read as
    the session's own writing, and the Stop put it on whichever card the session held first.
    Read off the commits HEAD's first-parent chain holds since the floor, never the reflog:

    - a merge commit brings everything it changed against its first parent, a conflict the
      session resolved in it included: git's "differs from every parent" (`diff-tree -c`) also
      names a file it joined cleanly from two merged branches, as every card's CHANGELOG.md;
    - every commit up to the last one on the chain a branch of `branches` points at (the
      branches the cards name; never the one checked out) is that branch's, as a fast-forward
      onto it leaves it;
    - a commit is picked when another local branch holds a commit of a DIFFERENT sha with the
      same patch id: a backup branch at the session's own commit holds the same sha.

    Every other commit, and every change in the tree over HEAD, is the session's own, and a
    path it wrote is never in the answer. Empty when git cannot say, which leaves every path
    the session's, as before.

    Two limits the graph sets. A card's branch cut from the chain with no commit of its own yet,
    an implementer's cut at the session's HEAD, points at a chain commit as a fast-forward does,
    so the session's commits up to that one read as the branch's, with no fast-forward, until it
    commits (its tip leaves the chain) or is deleted. After a rebase, a backup branch holding the
    old commits makes the rebased ones read as picked. Either way a commit is lost from the board
    only when no Stop came between it and the cut or the rebase: a Stop files what it finds, and
    filing is never undone.
    """
    if not since or not ctx.head:
        return set()
    chain = _first_parent_chain(ctx, authored_floor(ctx, since))
    fast_forwarded = _fast_forwarded(ctx, chain, branches)
    merges = [sha for sha, parents, _ in chain[fast_forwarded + 1:] if len(parents) > 1]
    picked = _picked(ctx, {sha: names for sha, parents, names in chain[fast_forwarded + 1:]
                           if len(parents) == 1 and names})
    brought: set[str] = set()
    own = _written_over_head(ctx)
    for at, (sha, _, names) in enumerate(chain):
        if at <= fast_forwarded or sha in merges or sha in picked:
            brought |= names
        else:
            own |= names
    return brought - own


def _first_parent_chain(ctx: GitContext, floor: str) -> list[tuple[str, list[str], set[str]]]:
    """(sha, parents, paths it changed against its first parent) for each commit of
    `floor..HEAD` on HEAD's first-parent chain, oldest first; empty when git cannot say."""
    code, log = _status(["-c", "core.quotePath=false", "log", "--first-parent", "--reverse",
                         "--diff-merges=first-parent", "--name-only", "--format=%x00%H %P",
                         f"{floor}..HEAD"], ctx.worktree_root)
    if code:
        return []
    chain = []
    for entry in log.split("\0")[1:]:
        head, _, names = entry.partition("\n")
        sha, *parents = head.split()
        chain.append((sha, parents, {rel for rel in names.splitlines() if rel}))
    return chain


def _fast_forwarded(ctx: GitContext, chain: list, branches: set[str]) -> int:
    """The index in `chain` of the last commit one of `branches`, but the one checked out,
    points at: every commit up to it came in with that branch. -1 for none."""
    heads = _run(["for-each-ref", "--format=%(objectname) %(refname:short)", "refs/heads"],
                 ctx.worktree_root, check=False).splitlines()
    named = branches - {ctx.branch, ""}
    tips = {line.partition(" ")[0] for line in heads if line.partition(" ")[2] in named}
    return max((at for at, (sha, _, _) in enumerate(chain) if sha in tips), default=-1)


def _written_over_head(ctx: GitContext) -> set[str]:
    """What the tree holds over HEAD, untracked files included: the session's, whatever HEAD is."""
    quiet = ["-c", "core.quotePath=false"]
    said = _run(quiet + ["diff", "--name-only", "HEAD"], ctx.worktree_root, check=False)
    said += "\n" + _run(quiet + ["ls-files", "--others", "--exclude-standard"], ctx.worktree_root,
                        check=False)
    return {rel for rel in said.splitlines() if rel}


def _picked(ctx: GitContext, commits: dict[str, set[str]]) -> set[str]:
    """The ones of `commits` (sha -> the paths it touched) another local branch holds under
    another sha: cherry-picked.

    Patch ids only of the commits of other branches that touch the same paths as one of
    `commits`, as a clean pick does: a CHANGELOG every branch writes made patching all the
    commits that touch one of its paths take 1.6 s in this repository.
    """
    if not commits:
        return set()
    root = ctx.worktree_root
    paths = sorted(set().union(*commits.values()))
    log = _run(["-c", "core.quotePath=false", "log", "--no-merges", "--branches", "^HEAD",
                "--name-only", "--format=%x00%H", "--", *paths], root, check=False)
    shapes = {frozenset(names) for names in commits.values()}
    elsewhere = [sha for sha, _, names in (entry.strip().partition("\n")
                                           for entry in log.split("\0")[1:])
                 if frozenset(rel for rel in names.splitlines() if rel) in shapes]
    if not elsewhere:
        return set()
    theirs = {line.split()[0] for line in _patch_ids(ctx, elsewhere)}
    return {line.split()[1] for line in _patch_ids(ctx, list(commits)) if line.split()[0] in theirs}


def _patch_ids(ctx: GitContext, commits: list[str]) -> list[str]:
    """`<patch id> <commit>` lines, `git patch-id --stable` over each commit's own diff."""
    root = ctx.worktree_root
    patches = _fed(["diff-tree", "-p", "--stdin"], root, "".join(f"{sha}\n" for sha in commits))
    return [line for line in _fed(["patch-id", "--stable"], root, patches + "\n").splitlines()
            if len(line.split()) == 2]


def _fed(args: list[str], cwd: Path | str, stdin: str) -> str:
    """`_run` with `stdin` on the command's input; "" when git fails."""
    proc = subprocess.run(["git", *args], input=stdin, cwd=str(cwd), env=quiet_env(),
                          capture_output=True, encoding="utf-8", errors="surrogateescape",
                          timeout=60)
    return proc.stdout if proc.returncode == 0 else ""


def _untracked_at(ctx: GitContext, since: str) -> dict[str, str]:
    """The untracked files the baseline captured, as path -> blob sha.

    `stash_baseline` files them in a third parent rather than in the commit's own tree, as
    `git stash push -u` does, so they are asked for by name. Empty for a baseline taken
    before 1.73.0 — which never held one, whatever it was asked for — or for a tree with
    none, in which case every untracked file reads as new, which is the behaviour this had
    always.

    By CONTENT and not by name: a file that was there and has since been rewritten is this
    session's change, and dropping it by name would hide it.
    """
    listing = _run(["ls-tree", "-r", f"{since}^3"], ctx.worktree_root, check=False)
    found: dict[str, str] = {}
    for line in listing.splitlines():
        meta, _, path = line.partition("\t")
        parts = meta.split()
        if path and len(parts) >= 3:
            found[path] = parts[2]
    return found


def stash_baseline(ctx: GitContext, floor: str = "") -> str:
    """A SHA covering HEAD plus the dirty working tree, without touching the tree.

    `floor`, an ancestor of HEAD, is where the session's commits are measured from when it is
    not HEAD (`sessions.adopt`): the snapshot takes it for first parent, or is it, when the
    tree holds nothing over HEAD.

    `git stash create` builds the commit objects and prints the SHA but does not
    modify the index, the working tree, or the stash reflog. Returns HEAD when the
    tree is clean (stash create prints nothing in that case).

    The untracked files the tree was already carrying go in a third parent, built here.
    `stash create` takes a message and nothing else, so the `-u` this used to pass was
    filed as that message and no baseline ever held an untracked file: every one a shared
    main checkout was carrying read as this session's work, another session's scratch as
    scope drift against a session that never opened it (#213, #255).
    """
    sha = _run(["stash", "create"], ctx.worktree_root, check=False)
    # VALIDATE, never trust the stdout. Mid-merge and mid-rebase `stash create` refuses
    # and prints its refusal, which was then stored as the session's baseline — a
    # baseline that resolves to nothing makes every diff empty, so the Stop gate saw no
    # changes and allowed every finish for the rest of that session. Silently.
    if not (sha and _run(["rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}"],
                         ctx.worktree_root, check=False)):
        sha = ""
    snapshot = _with_untracked(ctx, sha) or sha or ctx.head
    return _set_on(ctx, snapshot, floor) if floor and floor != ctx.head else snapshot


def _set_on(ctx: GitContext, snapshot: str, floor: str) -> str:
    """`snapshot` with `floor` for its first parent, its index and untracked parents kept:
    `start_of` then reads the floor, and `_taken_on` the HEAD the snapshot was taken on.
    `floor` itself when the tree held nothing over HEAD, or when git would not build it."""
    if snapshot == ctx.head:
        return floor
    root = ctx.worktree_root
    kept = _run(["rev-list", "--parents", "-n", "1", snapshot], root, check=False).split()[2:]
    message = _run(["log", "-1", "--format=%B", snapshot], root, check=False) or "WIP"
    args = ["commit-tree", f"{snapshot}^{{tree}}", "-p", floor]
    for parent in kept:
        args += ["-p", parent]
    return _object(root, args + ["-m", message], {**os.environ, **_BASELINE_IDENTITY}) or floor


# How much untracked content a baseline hashes. A session start that reads a gigabyte of
# somebody's data directory is a session start that times out, and past these the files
# are simply not recorded — which is how every baseline behaved before they ever were.
MAX_UNTRACKED_FILES = 2_000
MAX_UNTRACKED_BYTES = 64 * 1024 * 1024

# Who the baseline's commits say made them. They are objects no ref points at and nobody
# reads, and a machine with no identity configured must not lose its baseline over that.
_BASELINE_IDENTITY = {
    "GIT_AUTHOR_NAME": "claude-bestpractice", "GIT_AUTHOR_EMAIL": "baseline@claude-bestpractice",
    "GIT_COMMITTER_NAME": "claude-bestpractice",
    "GIT_COMMITTER_EMAIL": "baseline@claude-bestpractice",
}


def _with_untracked(ctx: GitContext, stash: str) -> str:
    """`stash` — or HEAD, when nothing tracked has changed — with the untracked files as a
    third parent, the shape `git stash push -u` gives them. "" when there are none, when
    there are more than a baseline records, or when git would not build it.

    Hashed through a throwaway index, so the tree's own index is never touched. Plumbing
    throughout: `git commit` would honour `commit.gpgSign`, and a session start waiting on
    a passphrase prompt is a session that never starts.
    """
    names = _untracked_names(ctx.worktree_root) if ctx.head else []
    if not names:
        return ""
    root, label = ctx.worktree_root, f"{ctx.branch}: {ctx.head[:7]}"
    env = {**os.environ, **_BASELINE_IDENTITY}
    untracked = _object(root, ["commit-tree", _tree_of(root, names, env),
                               "-m", f"untracked files on {label}"], env)
    index = f"{stash}^2" if stash else _object(
        root, ["commit-tree", f"{ctx.head}^{{tree}}", "-p", ctx.head, "-m", f"index on {label}"], env)
    if not (untracked and index):
        return ""
    message = (_run(["log", "-1", "--format=%B", stash], root, check=False) if stash else "") \
        or f"WIP on {label}"
    return _object(root, ["commit-tree", f"{stash or ctx.head}^{{tree}}", "-p", ctx.head,
                          "-p", index, "-p", untracked, "-m", message], env)


def _untracked_names(root: Path) -> list[str]:
    """The untracked files a baseline records, or none when there are more than it records."""
    listed = _run(["ls-files", "-z", "--others", "--exclude-standard"], root, check=False)
    # A trailing slash is a nested repository, which git lists and will not add.
    names = [name for name in listed.split("\0") if name and not name.endswith("/")]
    if len(names) > MAX_UNTRACKED_FILES or _bytes_in(root, names) > MAX_UNTRACKED_BYTES:
        return []
    return names


def _tree_of(root: Path, names: list[str], env: dict[str, str]) -> str:
    """A tree object holding exactly these files as they are on disk, built in an index of
    its own. "" when git would not build it — which `commit-tree` then refuses."""
    with tempfile.TemporaryDirectory() as scratch:
        own = {**env, "GIT_INDEX_FILE": str(Path(scratch) / "index")}
        added = subprocess.run(
            ["git", "update-index", "--add", "-z", "--stdin"], input="\0".join(names),
            cwd=str(root), env=own, capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=60,
        )
        return _object(root, ["write-tree"], own) if added.returncode == 0 else ""


def _bytes_in(root: Path, names: list[str]) -> int:
    """The size on disk of these paths under `root`, counting what cannot be read as nothing."""
    total = 0
    for name in names:
        try:
            total += (root / name).lstat().st_size
        except OSError:
            continue
    return total


def _object(root: Path, args: list[str], env: dict[str, str]) -> str:
    """The object name one object-writing git command prints, or "" when it failed."""
    try:
        proc = subprocess.run(
            ["git", *args], cwd=str(root), env=env, capture_output=True,
            encoding="utf-8", errors="surrogateescape", timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def resolve_for_cli(cwd: Path | str | None = None) -> GitContext:
    """Resolve, or exit with a sentence instead of a stack trace.

    Being outside a repository is an ordinary thing to do — every command here is
    repo-scoped, and a traceback reads as "this tool is broken" rather than "you are in
    the wrong directory".
    """
    try:
        return resolve(cwd)
    except GitError as exc:
        raise SystemExit(f"claude-bestpractice: {exc}\nRun this inside a git repository.")


def blob_sha(ctx: GitContext, relpath: str) -> str | None:
    """Content hash of a tracked file, for provenance stamping.

    Content-addressed, never mtime: creating a worktree or checking out a branch
    resets mtimes and would invalidate every cached claim at once.
    """
    out = _run(["hash-object", "--", relpath], ctx.worktree_root, check=False)
    return out or None


# The remote whose HEAD names the trunk. A clone names the one it came from `origin`, and every
# remote-tracking ref this plugin reads is under it.
TRUNK_REMOTE = "origin"


@dataclass(frozen=True)
class Trunk:
    """The branch this repository integrates into, as git names it (`trunk`).

    `name` is the branch, `main`; `ref` is where this clone holds it: `origin/main` where the
    remote's copy is here, `main` where only the local branch is; `remote` is the remote's copy
    alone, for a reader that must never measure from a local trunk a session may have committed
    to. "" for each where git names no trunk.
    """

    name: str = ""
    ref: str = ""
    remote: str = ""


def trunk(ctx: GitContext) -> Trunk:
    """The trunk, read from git, and the one place anything here asks (decision 0137).

    `refs/remotes/origin/HEAD` first: it is the remote's own HEAD as `clone`, and every plain
    `fetch` since git 2.48, recorded it. Without it, what this repository's config names:
    `init.defaultBranch` where it is set, then the local branch the checked-out one tracks.
    Only when git has no answer, the one of `main` and `master` this clone holds, and nothing
    where it holds both.

    Not `git var GIT_DEFAULT_BRANCH`: where nothing is configured it answers git's own built-in
    name for a NEW repository, `master` today and `main` from git 3.0, which is a fact about
    the git binary and not about this clone, and it made `master` the trunk of a clone that
    holds both names, the one case the last resort refuses to guess.

    One git process where the remote's HEAD is recorded: the refs, their upstreams and where
    `origin/HEAD` points come back from one `for-each-ref`, since every gate asks this.

    Seven readers used to answer this from four lists of names, and disagreed: in a repository
    whose trunk was `develop` and had no `origin/HEAD` one said there was no trunk while three
    said `develop`, and a re-adopted record was measured from HEAD.
    """
    code, listed = _status(["for-each-ref", "--format=%(refname)%09%(upstream)%09%(symref)",
                            "refs/heads/", f"refs/remotes/{TRUNK_REMOTE}/"], ctx.worktree_root)
    # Padded: the output is stripped, so the last line loses the tabs of its empty fields.
    rows = [(*line.split("\t"), "", "")[:3] for line in listed.splitlines()] if code == 0 else []
    held = {ref: upstream for ref, upstream, _ in rows}
    prefix = f"refs/remotes/{TRUNK_REMOTE}/"
    pointed = next((target for ref, _, target in rows if ref == f"{prefix}HEAD"), "")
    if pointed.startswith(prefix) and pointed in held:
        return _held_as(held, pointed[len(prefix):])
    return _trunk_git_names(ctx, held)


def _trunk_git_names(ctx: GitContext, held: dict[str, str]) -> Trunk:
    """The trunk where the remote's HEAD is not recorded: the branch git is configured to name,
    held here. `held` is every local and `origin` ref, to its upstream."""
    named = [_run(["config", "--get", "init.defaultBranch"], ctx.worktree_root, check=False)]
    tracked = held.get(f"refs/heads/{ctx.branch}", "")
    if tracked.startswith("refs/heads/"):
        named.append(tracked[len("refs/heads/"):])
    for name in named:
        found = _held_as(held, name)
        if found.name:
            return found
    # The last resort, used only when git has no answer: the one of these two names held here.
    candidates = [found for found in (_held_as(held, "main"), _held_as(held, "master"))
                  if found.name]
    return candidates[0] if len(candidates) == 1 else Trunk()


def _held_as(held: dict[str, str], name: str) -> Trunk:
    """`name` as the trunk, by the copy this clone holds; empty where it holds none."""
    if name and f"refs/remotes/{TRUNK_REMOTE}/{name}" in held:
        return Trunk(name, f"{TRUNK_REMOTE}/{name}", f"{TRUNK_REMOTE}/{name}")
    if name and f"refs/heads/{name}" in held:
        return Trunk(name, name, "")
    return Trunk()


def copy_of(ctx: GitContext, name: str) -> str:
    """The ref this clone holds branch `name` under: the remote's copy before the local one, as
    a pull request into it is measured. "" where it holds neither."""
    for ref in (f"{TRUNK_REMOTE}/{name}", name):
        if name and _status(["rev-parse", "--verify", "--quiet", f"refs/{'remotes/' if ref != name else 'heads/'}{ref}^{{commit}}"],
                            ctx.worktree_root)[0] == 0:
            return ref
    return ""


def fork_point(ctx: GitContext) -> str:
    """Where HEAD left the trunk, the merge base of the two; "" with no trunk or no history."""
    ref = trunk(ctx).ref
    if not ref or not ctx.head:
        return ""
    return _run(["merge-base", "HEAD", ref], ctx.worktree_root, check=False)


def known_branches(ctx: GitContext) -> set[str] | None:
    """Every branch name this clone knows, local or remote-tracking. None when git cannot say.

    One call, whatever the branch count, and None rather than an empty set on failure: an
    unreadable ref store must not read as every branch deleted.
    """
    code, listed = _status(
        ["for-each-ref", "--format=%(refname)", "refs/heads/", "refs/remotes/"], ctx.worktree_root
    )
    if code != 0:
        return None
    names: set[str] = set()
    for ref in listed.splitlines():
        if ref.startswith("refs/heads/"):
            names.add(ref[len("refs/heads/"):])
        elif ref.startswith("refs/remotes/"):
            # refs/remotes/<remote>/<branch>, and the branch keeps any slashes of its own.
            names.add(ref.split("/", 3)[-1])
    return names


def is_ancestor(ctx: GitContext, maybe_ancestor: str, descendant: str = "HEAD") -> bool:
    proc = subprocess.run(
        ["git", "merge-base", "--is-ancestor", maybe_ancestor, descendant],
        cwd=str(ctx.worktree_root),
        capture_output=True,
        encoding="utf-8",
        errors="surrogateescape",
        timeout=30,
    )
    return proc.returncode == 0


def worktree_paths(ctx: GitContext) -> list[Path]:
    """Every registered worktree of this clone, main checkout first. Raises `GitError` when
    git could not list them.

    Used to validate a session record: a live pid is not enough, the worktree must
    still be registered. A session whose worktree was removed is dead even if some
    unrelated process inherited its pid.

    A failure is never "no trees": a listing that succeeds always names the main checkout.
    `git worktree list` dies with 128 for as long as a sibling's `git worktree add` has made
    `.git/worktrees/<id>/commondir` and not yet written it (decision 0104), and read as an
    empty list that sent a write into a live sibling's tree, dropped a database another tree
    still named and gave a card a number already taken (decision 0105). Each caller decides
    what not knowing means for it.
    """
    out = _run(["worktree", "list", "--porcelain"], ctx.worktree_root)
    trees: list[Path] = []
    for line in out.splitlines():
        if line.startswith("worktree "):
            with contextlib.suppress(OSError, RuntimeError):
                trees.append(hostos.resolve(Path(line[len("worktree "):])))
    return trees
