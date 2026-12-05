"""Card 0158: a session start in a repository with many worktrees is fast again.

The founder's clone (fuddy, 51 linked trees), 05.12: SessionStart 18.5 s on the first start after
an update and 7.7-8.4 s after it; 4-5 s in November. Measured on a copy of that clone and on its
transcripts (3.82 GB in 607 files), both costs are work a start does for lines it keeps for
`claude-bp status` and never injects (decision 0160):

- `migrate.line` -> `parked_by_hand` -> `made_by_a_session` opens every transcript of the
  repository at every start once the clone holds a `TODO-*.md` that is no adopt pointer. fuddy
  tracks one since August, and the scan arrived in v2.25.0 (30.11): 4.3 s from the page cache,
  20.4 s from disk, which is the 18.5 s start after an update.
- `_removable_line` -> `worktree.needs_a_decision` runs git commands in every linked tree
  (`_delivered`, `_status_of`, `lost_with`): 640 git commands, 75% of a start on the copy.

And what those lines say stays true where they are read: `claude-bp status` names a tree merged
since, and stops naming one that took new work or a session, after starts that did none of it.

Observed, never mocked: the gate runs as the harness runs it, its event on stdin, under an audit
hook that writes down each file it opens and each process it starts.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import unittest
import uuid
from pathlib import Path

from helpers import BIN, RepoCase, git, session_record_for

from claude_bestpractice import sessions, spend, worktree

# One JSON line per file the gate opens and per process it starts, from every module it imports:
# a command nobody waits on, a shell, `env git` and `os.system` are each heard as what they run.
_OBSERVER = r'''
import json, os, runpy, sys
heard = open(sys.argv[1], "w", encoding="utf-8")
def text(value):
    return os.fsdecode(os.fspath(value)) if isinstance(value, (str, bytes, os.PathLike)) else str(value)
def argv(value):
    return [text(part) for part in value] if isinstance(value, (list, tuple)) else [text(value)]
SPAWNS = {"os.system": 0, "os.posix_spawn": 1, "os.exec": 1, "os.spawn": 2, "os.fork": None,
          "os.forkpty": None, "os.startfile": 0, "pty.spawn": 0}
def listen(event, args):
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        said = ["open", text(args[0])]
    elif event == "subprocess.Popen":
        said = ["run", argv(args[1])]
    elif event in SPAWNS:
        said = ["spawn", [event] + (argv(args[SPAWNS[event]]) if SPAWNS[event] is not None else [])]
    else:
        return
    heard.write(json.dumps(said) + "\n")
    heard.flush()
sys.addaudithook(listen)
gate = sys.argv[2]
sys.argv = [gate]
runpy.run_path(gate, run_name="__main__")
'''

# What a tree nobody is in costs a start today: 15 git commands for one with unmerged work, about
# five for a merged one. What a start may still spend on a tree it only lists is at most this.
PER_TREE = 2


def left_alone(tree: Path) -> None:
    """Backdate what says a tree was touched past the board's quiet window, as fuddy's trees were:
    every one untouched since 21.11."""
    long_ago = time.time() - worktree._QUIET_SECONDS - 60
    meta = worktree._gitdir_of(tree)
    for path in (tree, *((meta / "HEAD", meta / "index", meta / "logs" / "HEAD") if meta else ())):
        if path.exists():
            os.utime(path, (long_ago, long_ago))


def is_git(argv: list[str]) -> bool:
    return bool(argv) and Path(argv[0]).name in ("git", "git.exe")


class StartCase(RepoCase):
    """A repository with a trunk on its remote, as a fetch leaves it, and starts to observe."""

    gates = BIN

    def setUp(self) -> None:
        super().setUp()
        self.write("src/app.py", "x = 1\n")
        self.commit("a history to branch from")
        self.trunk()
        # The spend scan reads every project's week of transcripts at the first start of a week,
        # by design (`spend.weekly_line`); this card is about what every start reads.
        week = spend.week_file()
        week.parent.mkdir(parents=True, exist_ok=True)
        week.write_text(json.dumps({"at": time.time(), "shown": True}), encoding="utf-8")

    def trunk(self) -> None:
        """The remote's copy of the trunk, where a fetch would leave it (decision 0137)."""
        git(["update-ref", "refs/remotes/origin/main", "HEAD"], self.repo)

    def start(self, session_id: str = "s9") -> list[list]:
        """One session start: [kind, what] for each file it opened and each process it started."""
        observer = self.tmp / "observe.py"
        observer.write_text(_OBSERVER, encoding="utf-8")
        heard = self.tmp / f"heard-{uuid.uuid4().hex}.jsonl"
        ran = subprocess.run(
            [sys.executable, str(observer), str(heard), str(self.gates / "session-start")],
            input=json.dumps({"cwd": str(self.repo), "session_id": session_id,
                              "hook_event_name": "SessionStart", "source": "startup"}),
            capture_output=True, text=True, cwd=str(self.repo), timeout=180)
        self.assertEqual(0, ran.returncode, ran.stderr)
        self.assertIn("additionalContext", ran.stdout, "precondition: the start said its board")
        return [json.loads(line) for line in heard.read_text(encoding="utf-8").splitlines()
                if line.strip()]

    def an_ordinary_start(self) -> list[list]:
        """The second of two starts, the one observed: the first does what changed since the last
        start once, which a start may do; the second is every start after it."""
        self.start()
        heard = self.start()
        others = [what for kind, what in heard
                  if kind == "spawn" or (kind == "run" and not is_git(what))]
        self.assertEqual([], others, "a start started more than git: work handed to another "
                                     "process is still work the start causes")
        return heard

    def git_commands(self) -> int:
        return sum(1 for kind, what in self.an_ordinary_start() if kind == "run" and is_git(what))

    def trees_line(self) -> str:
        """The line of `claude-bp status` that names trees nobody is in, or "": a tree's name is
        also said elsewhere there (a session in it, a repair that moved it)."""
        return next((line for line in self.status().splitlines() if "TREES NOBODY IS IN" in line), "")

    def status(self) -> str:
        """What the founder reads."""
        ran = subprocess.run([sys.executable, str(self.gates / "claude-bp"), "status"],
                             cwd=str(self.repo), capture_output=True, text=True, timeout=180)
        self.assertEqual(0, ran.returncode, ran.stderr)
        return ran.stdout

    def a_tree(self, name: str, merged: str = "") -> Path:
        """A tree over a branch with one commit, untouched for hours. `merged`: "merge" or
        "squash" takes the branch into the trunk, as a pull request would."""
        tree = self.add_worktree(name)
        self.new_work(tree, name)
        if merged:
            self.into_the_trunk(name, squash=merged == "squash")
        left_alone(tree)
        return tree

    def new_work(self, tree: Path, name: str) -> None:
        (tree / f"{name}-{uuid.uuid4().hex[:6]}.py").write_text("y = 2\n", encoding="utf-8")
        git(["add", "-A"], tree)
        git(["commit", "-qm", f"work on {name}"], tree)

    def into_the_trunk(self, branch: str, squash: bool = False) -> None:
        if squash:
            git(["merge", "--squash", "-q", branch], self.repo)
            git(["commit", "-qm", f"{branch} (#1)"], self.repo)
        else:
            git(["merge", "--no-ff", "-q", "-m", f"merge {branch}", branch], self.repo)
        self.trunk()

    def transcript(self, made: Path | None = None) -> Path:
        """Another session's transcript of this repository, filed where Claude Code files it:
        under the main checkout's path, each character that is no letter or digit a `-`. With
        `made`, it holds the Write that created that file."""
        key = re.sub(r"[^A-Za-z0-9]", "-", worktree.main_checkout(self.ctx()).as_posix())
        harness = str(uuid.uuid4())
        path = Path.home() / ".claude" / "projects" / key / f"{harness}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [{"type": "user", "sessionId": harness, "timestamp": "2026-12-01T10:00:00.000Z",
                  "message": {"role": "user", "content": "keep a list of what is left"}}]
        if made:
            lines.append({"type": "user", "sessionId": harness, "timestamp": "2026-12-01T10:00:05.000Z",
                          "toolUseResult": {"type": "create", "filePath": str(made),
                                            "content": "- [ ] x\n"}})
        # Compact, as Claude Code writes it: `made_by_a_session` looks for `"type":"create"`.
        path.write_text("".join(json.dumps(line, separators=(",", ":")) + "\n" for line in lines),
                        encoding="utf-8")
        return path

    def assert_opens_none(self, heard: list[list], planted: list[Path]) -> None:
        opened = {os.path.realpath(what) for kind, what in heard if kind == "open"}
        read = [path.name for path in planted if os.path.realpath(path) in opened]
        self.assertEqual([], read, "a session start opened other sessions' transcripts; in fuddy "
                                   "that is 3.82 GB at every start, 4.3 s warm and 20.4 s from disk")

    def assert_costs_at_most(self, ran: int, before: int, trees: int) -> None:
        self.assertLessEqual(ran - before, trees * PER_TREE,
                             f"a start ran {before} git commands, then {ran} with {trees} more "
                             f"tree(s) standing: {(ran - before) / trees:.1f} per tree, at most "
                             f"{PER_TREE} allowed. fuddy keeps 51.")


class TestAStartReadsNoOtherSessionsTranscripts(StartCase):
    """Criterion 1: a TODO file kept in the repository no longer makes every start read every
    transcript of it."""

    def test_a_kept_todo_file_does_not_make_a_start_open_the_transcripts(self):
        # Written by hand: no transcript holds its Write, so no start ever adopts it, and each
        # start looks through every transcript again. fuddy's: 0 hits in 607 files.
        self.write("docs/TODO-later.md", "# TODO: later\n\n- [ ] the polymers\n")
        self.commit("a TODO list kept by hand, as fuddy keeps docs/scoring/TODO-dictionary-realign.md")
        planted = [self.transcript() for _ in range(3)]
        self.assert_opens_none(self.an_ordinary_start(), planted)


class TestAStartDoesNotGrowWithTheTrees(StartCase):
    """Criterion 2: the trees a clone keeps standing do not each cost a start git commands,
    whatever state each is in: work the trunk lacks, merged, merged by squash."""

    KINDS = ("", "merge", "squash")

    def test_ten_trees_left_standing_cost_a_start_what_two_do(self):
        for n in range(2):
            self.a_tree(f"feat-{n}", self.KINDS[n % 3])
        two = self.git_commands()
        for n in range(2, 10):
            self.a_tree(f"feat-{n}", self.KINDS[n % 3])
        self.assert_costs_at_most(self.git_commands(), two, trees=8)


class TestStatusStaysTrueAfterCheapStarts(StartCase):
    """Criteria 4-6: what `claude-bp status` says about the trees and the scratch TODO files is
    true when it is read, after starts that no longer work it out. A verdict kept from an earlier
    start and never worked out again fails here."""

    def test_a_tree_merged_after_a_start_is_named_with_its_command(self):
        before = self.git_commands()
        self.a_tree("left-behind")
        self.start()  # its work is not in the trunk yet: nobody may remove it
        self.into_the_trunk("left-behind")
        left_alone(self.tmp / "left-behind")

        self.assert_costs_at_most(self.git_commands(), before, trees=1)
        named = self.trees_line()
        self.assertIn("left-behind", named)
        self.assertIn("worktree remove", named)
        self.assertTrue((self.tmp / "left-behind").is_dir(), "naming a tree removes nothing")

    def test_a_named_tree_that_takes_new_work_is_named_no_longer(self):
        before = self.git_commands()
        tree = self.a_tree("picked-up-again", merged="merge")
        self.start()
        self.assertIn("picked-up-again", self.trees_line(), "precondition: the merged tree is named")
        self.new_work(tree, "picked-up-again")
        left_alone(tree)

        self.assert_costs_at_most(self.git_commands(), before, trees=1)
        self.assertNotIn("TREES NOBODY IS IN", self.status(),
                         "a tree holding work the trunk lacks was offered for removal")

    def test_a_named_tree_a_session_works_in_is_named_no_longer(self):
        before = self.git_commands()
        self.a_tree("still-working")
        self.a_tree("still-left", merged="merge")
        tree = self.a_tree("occupied", merged="merge")
        self.start()
        self.assertIn("occupied", self.trees_line(), "precondition: the merged tree is named")
        record = session_record_for(self.ctx(), "s2")
        record.worktree = tree.as_posix()
        sessions.register(self.ctx(), record)

        self.assert_costs_at_most(self.git_commands(), before, trees=3)
        named = self.trees_line()
        self.assertIn("still-left", named, "the merged tree nobody is in is no longer named")
        self.assertNotIn("occupied", named, "a tree a live session is in was offered for removal")

    def test_a_scratch_todo_a_session_wrote_is_named_with_the_adopt_command(self):
        self.start()  # a clone's first start runs its repairs, one of which adopts such files
        todo = self.write("docs/TODO-later.md", "# TODO: later\n\n- [ ] the polymers\n")
        planted = [self.transcript(made=todo)]

        self.assert_opens_none(self.an_ordinary_start(), planted)
        said = self.status()
        self.assertIn("scratch TODO file(s)", said)
        self.assertIn("claude-bp-plan adopt --brief docs/TODO-later.md", said)
        self.assertTrue(todo.is_file())


if __name__ == "__main__":
    unittest.main()
