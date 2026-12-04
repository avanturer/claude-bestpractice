"""Card 0158: a session start in a repository with many worktrees is fast again.

The founder's clone (fuddy, 51 linked trees), 05.12: SessionStart 18.5 s on the first start after
an update and 7.7-8.4 s after it; 4-5 s in November. Measured on a copy of that clone and on its
transcripts (3.82 GB in 607 files), both costs are work a start does for lines it keeps for
`claude-bp status` and never injects (decision 0160):

- `migrate.line` -> `parked_by_hand` -> `made_by_a_session` opens every transcript of the
  repository at every start once the clone holds a `TODO-*.md` that is no adopt pointer. fuddy
  tracks one since August, and the scan arrived in v2.25.0 (30.11): 4.3 s from the page cache,
  20.4 s from disk, which is the 18.5 s start after an update.
- `_removable_line` -> `worktree.needs_a_decision` runs about twelve git commands per linked tree
  (`_delivered`, `_status_of`): 640 git commands, 75% of a start on the copy.

Observed, never mocked: the gate runs as the harness runs it, its event on stdin, under an audit
hook that writes down each file it opens and each command it starts.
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

from helpers import BIN, RepoCase, git

from claude_bestpractice import spend, worktree

# One JSON line per file the gate opens and per command it starts, from every module it imports.
_OBSERVER = r'''
import json, os, runpy, sys
heard = open(sys.argv[1], "w", encoding="utf-8")
def listen(event, args):
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        heard.write(json.dumps(["open", os.fsdecode(os.fspath(args[0]))]) + "\n")
    elif event == "subprocess.Popen":
        argv = args[1] if isinstance(args[1], (list, tuple)) else [args[1]]
        heard.write(json.dumps(["run", [os.fsdecode(a) if isinstance(a, (str, bytes, os.PathLike))
                                         else str(a) for a in argv]]) + "\n")
    else:
        return
    heard.flush()
sys.addaudithook(listen)
gate = sys.argv[2]
sys.argv = [gate]
runpy.run_path(gate, run_name="__main__")
'''

# What the trees check costs a start today, per linked tree nobody is in: about twelve. What a
# start may still spend on a tree it only lists (its own tree's lookup, the board) is at most this.
PER_TREE = 2


def left_alone(tree: Path) -> None:
    """Backdate what says a tree was touched past the board's quiet window, as fuddy's trees were:
    every one untouched since 21.11."""
    long_ago = time.time() - worktree._QUIET_SECONDS - 60
    meta = worktree._gitdir_of(tree)
    for path in (tree, *((meta / "HEAD", meta / "index", meta / "logs" / "HEAD") if meta else ())):
        if path.exists():
            os.utime(path, (long_ago, long_ago))


class StartCase(RepoCase):
    """A repository with a trunk on its remote, as a fetch leaves it, and a start to observe."""

    gates = BIN

    def setUp(self) -> None:
        super().setUp()
        self.write("src/app.py", "x = 1\n")
        self.commit("a history to branch from")
        git(["update-ref", "refs/remotes/origin/main", "HEAD"], self.repo)
        # The spend scan reads every project's week of transcripts at the first start of a week,
        # by design (`spend.weekly_line`); this card is about what every start reads.
        week = spend.week_file()
        week.parent.mkdir(parents=True, exist_ok=True)
        week.write_text(json.dumps({"at": time.time(), "shown": True}), encoding="utf-8")

    def start(self, session_id: str = "s9") -> list[list]:
        """One session start: [kind, what] for each file it opened and each command it ran."""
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


class TestAStartReadsNoOtherSessionsTranscripts(StartCase):
    """Criterion 1: a TODO file kept in the repository no longer makes every start read every
    transcript of it."""

    def test_a_kept_todo_file_does_not_make_a_start_open_the_transcripts(self):
        # Written by hand: no transcript holds its Write, so no start ever adopts it, and each
        # start looks through every transcript again. fuddy's: 0 hits in 607 files.
        self.write("docs/TODO-later.md", "# TODO: later\n\n- [ ] the polymers\n")
        self.commit("a TODO list kept by hand, as fuddy keeps docs/scoring/TODO-dictionary-realign.md")
        planted = [self.transcript() for _ in range(3)]
        self.start()  # the first start in a clone does its once-only work, repairs among it

        opened = {os.path.realpath(what) for kind, what in self.start() if kind == "open"}
        read = [path.name for path in planted if os.path.realpath(path) in opened]
        self.assertEqual([], read, "a session start opened other sessions' transcripts; in fuddy "
                                   "that is 3.82 GB at every start, 4.3 s warm and 20.4 s from disk")


class TestAStartDoesNotGrowWithTheTrees(StartCase):
    """Criterion 2: the trees a clone keeps standing do not each cost a start git commands."""

    def trees(self, names: list[str]) -> None:
        """Trees over branches with work the trunk does not have, untouched for hours: the 36 of
        fuddy's 50 that `_delivered` was asked about."""
        for name in names:
            tree = self.add_worktree(name)
            (tree / f"{name}.py").write_text("y = 2\n", encoding="utf-8")
            git(["add", "-A"], tree)
            git(["commit", "-qm", f"work on {name}"], tree)
            left_alone(tree)

    def git_commands(self) -> int:
        """What the second of two starts runs: the first does what changed since the last."""
        self.start()
        return sum(1 for kind, what in self.start()
                   if kind == "run" and Path(what[0]).name in ("git", "git.exe"))

    def test_ten_trees_left_standing_cost_a_start_what_two_do(self):
        self.trees([f"feat-{n}" for n in range(2)])
        two = self.git_commands()
        self.trees([f"feat-{n}" for n in range(2, 10)])
        ten = self.git_commands()

        self.assertLessEqual(ten - two, 8 * PER_TREE,
                             f"a start ran {two} git commands with 2 trees standing and {ten} with "
                             f"10: {(ten - two) / 8:.1f} per tree, at most {PER_TREE} allowed. fuddy "
                             "keeps 51.")


if __name__ == "__main__":
    unittest.main()
