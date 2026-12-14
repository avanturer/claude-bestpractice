"""The replay judges its calls across workers, both trees at once, against the trunk as it stood when the run
began (card 0185).

`make replay` took seventeen minutes over 80,883 calls on 05.12: one process a tree, each line asking
git for the repository's working trees. Neither side's verdicts are kept between runs: a shell line's
verdict reads the disk, so a kept one could pass a replay that a fresh run fails. Driven on a throwaway
clone whose gates are stubs that log each line they are asked about, and in which process, so what was
asked, where and how often is read off the log.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# First: it puts the plugin's library on the path, as `helpers` does.
from test_the_replay_runs_once_per_gate_sources import ROOT, SOURCES, _git, clone_with_gates

from vibecode_bestway import formerly
from vibecode_bestway.hostos import remove_tree


def _git_out(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


LINES = [f"ls {n}" for n in range(8)] + ["both refuse", "only the trunk refuses", "only here refuses"]


def _gate(side: str, refused: str) -> str:
    """A pre-tool whose `guarded_state_named` logs `side`, its pid and the line, and refuses a line
    holding `refused` or "both"; `_trees_of` logs each time it is asked. With REPLAY_MOVE ("REPO SHA")
    each line also moves REPO's origin/main to SHA, as a fetch during the run would."""
    return f'''import os
import subprocess


def _log(what):
    with open(os.environ["REPLAY_LOG"], "a", encoding="utf-8") as out:
        out.write(what + "\\n")


def _trees_of(common):
    _log(f"trees {side} {{os.getpid()}}")
    return []


def guarded_state_named(line, here, tier_b, trees=None):
    if os.environ.get("REPLAY_MOVE"):  # a fetch landing while the replay runs
        repo, to = os.environ["REPLAY_MOVE"].split()
        subprocess.run(["git", "-C", repo, "update-ref", "refs/remotes/origin/main", to], check=True)
    if trees is None:
        trees = _trees_of(tier_b.parent)
    _log(f"line {side} {{os.getpid()}} {{line}}")
    return "x" if "both" in line or "{refused}" in line else ""
'''


def _replay_module():
    spec = importlib.util.spec_from_file_location("replay_under_test", ROOT / "tools" / "replay.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestTheReplayJudgesInParallel(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = clone_with_gates(self, _gate("trunk", "only the trunk"))
        self.gate = self.repo / "plugin" / "bin" / "pre-tool"
        self.gate.write_text(_gate("here", "only here"))
        _git(self.repo, "commit", "-qam", "this tree")
        self.config = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.config)
        self.transcript = self.config / "projects" / "p" / "s.jsonl"
        self.transcript.parent.mkdir(parents=True)
        for line in LINES:
            self.add_call(line)
        self.log = self.config / "log"

    def add_call(self, line: str) -> None:
        record = {"cwd": str(self.repo), "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": line}}]}}
        with self.transcript.open("a", encoding="utf-8") as out:
            out.write(json.dumps(record) + "\n")

    def replay(self, *flags: str, env: dict | None = None) -> subprocess.CompletedProcess:
        self.log.write_text("")
        return subprocess.run(
            [sys.executable, "tools/replay.py", *flags, "--sources", *SOURCES], cwd=self.repo,
            capture_output=True, text=True,
            env={**os.environ, "CLAUDE_CONFIG_DIR": str(self.config), "REPLAY_LOG": str(self.log),
                 **(env or {})})

    def asked(self, kind: str, side: str) -> list[list[str]]:
        """Each logged `kind` ("line" or "trees") of `side`, as [pid, line]."""
        return [entry.split(" ", 3)[2:] for entry in self.log.read_text().splitlines()
                if entry.split(" ", 2)[:2] == [kind, side]]

    def test_the_verdict_is_the_same_across_one_worker_and_several(self):
        one = self.replay("--jobs", "1")
        several = self.replay("--jobs", "4")

        self.assertEqual(1, one.returncode, one.stdout + one.stderr)
        self.assertEqual((one.returncode, one.stdout), (several.returncode, several.stdout))
        self.assertIn("this tree refuses 2, origin/main refuses 2", several.stdout)
        self.assertIn("1 call(s) origin/main refuses are let through here", several.stdout)
        self.assertIn("only here refuses", several.stdout)

    def test_refusals_are_listed_in_the_order_the_sessions_made_them(self):
        """As one process listed them: what workers return is put back in the transcript's order."""
        added = [f"only here refuses {n}" for n in range(6)]
        for line in added:
            self.add_call(line)

        done = self.replay("--jobs", "3")

        listed = [line.strip() for line in done.stdout.splitlines() if line.strip().startswith("only here")]
        self.assertEqual(["only here refuses", *added], listed, done.stdout)

    def test_both_trees_are_judged_across_workers(self):
        done = self.replay("--jobs", "4")

        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        for side in ("here", "trunk"):
            asked = self.asked("line", side)
            self.assertEqual(sorted(LINES), sorted(line for _, line in asked), side)
            self.assertGreater(len({pid for pid, _ in asked}), 1, f"{side}: one worker judged it all")

    def test_the_trees_of_a_repository_are_asked_once_a_worker(self):
        self.replay("--jobs", "1")
        self.assertEqual(1, len(self.asked("trees", "here")), self.log.read_text())

    def test_every_run_asks_both_trees_afresh(self):
        """A Bash line's verdict reads the disk (the working trees, the directory's `.git`), so no
        verdict is kept for the next run to trust."""
        first = self.replay()
        again = self.replay()

        for side in ("here", "trunk"):
            self.assertEqual(sorted(LINES), sorted(line for _, line in self.asked("line", side)), side)
        self.assertEqual((first.returncode, first.stdout), (again.returncode, again.stdout))
        self.assertFalse((self.common() / "replay-trunk").exists())

    def test_a_trunk_moved_during_the_run_does_not_mix_trunks(self):
        """The trunk is read as a commit once, at the start: what is judged and the pass the run
        remembers both name that commit, whatever a fetch does to origin/main meanwhile."""
        trunk = _git_out(self.repo, "rev-parse", "origin/main")
        self.gate.write_text(_gate("here", "only the trunk") + "# agrees with the trunk\n")
        _git(self.repo, "commit", "-qam", "this tree agrees with the trunk")
        head = _git_out(self.repo, "rev-parse", "HEAD")

        done = self.replay("--once", env={"REPLAY_MOVE": f"{self.repo} {head}"})

        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(head, _git_out(self.repo, "rev-parse", "origin/main"), "the fetch did not land")
        self.assertEqual(sorted(LINES), sorted(line for _, line in self.asked("line", "trunk")))
        _git(self.repo, "update-ref", "refs/remotes/origin/main", trunk)
        self.assertIn("passed over these sources", self.replay("--once").stdout,
                      "the pass was not remembered under the trunk it was judged against")
        _git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        self.assertIn("distinct calls", self.replay("--once").stdout,
                      "the pass was remembered under the trunk that landed during the run")

    def test_a_skip_says_when_the_sources_passed(self):
        _git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.assertEqual(0, self.replay("--once").returncode)

        again = self.replay("--once")

        self.assertRegex(again.stdout, r"passed over these sources against origin/main at \d{4}-\d\d-\d\d \d\d:\d\d")
        self.assertNotIn("distinct calls", again.stdout)

    def test_a_pass_remembered_before_times_were_kept_still_skips(self):
        _git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.assertEqual(0, self.replay("--once").returncode)
        passed = self.common() / "replay-passed"
        passed.write_text("".join(line.split("\t")[0] + "\n" for line in passed.read_text().splitlines()))

        again = self.replay("--once")

        self.assertIn("passed over these sources against origin/main, skipped", again.stdout)

    def common(self) -> Path:
        return self.repo / ".git"


class TestATrunkFromBeforeTheRenameIsJudged(unittest.TestCase):
    """The trunk a renamed tree is first replayed against is 3.x: its package and its Tier B go by the
    names `formerly` keeps. Judged under this tree's names it failed every worker on the import."""

    def test_each_tree_is_judged_under_its_own_names(self):
        gate = ("import os\n\n\ndef guarded_state_named(line, here, tier_b):\n"
                "    with open(os.environ['REPLAY_LOG'], 'a', encoding='utf-8') as out:\n"
                "        out.write(tier_b.name + '\\n')\n"
                "    return ''\n")
        repo = clone_with_gates(self, gate)
        _git(repo, "mv", "plugin/lib/vibecode_bestway", f"plugin/lib/{formerly.PACKAGE}")
        _git(repo, "commit", "-qm", "the trunk, before the rename")
        _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        _git(repo, "mv", f"plugin/lib/{formerly.PACKAGE}", "plugin/lib/vibecode_bestway")
        shutil.copy(ROOT / "plugin" / "lib" / "vibecode_bestway" / "formerly.py",
                    repo / "plugin" / "lib" / "vibecode_bestway" / "formerly.py")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "the rename")
        config = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, config)
        transcript = config / "projects" / "p" / "s.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text(json.dumps({"cwd": str(repo), "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}}) + "\n")
        log = config / "log"
        log.write_text("")

        done = subprocess.run([sys.executable, "tools/replay.py", "--sources", *SOURCES], cwd=repo,
                              capture_output=True, text=True,
                              env={**os.environ, "CLAUDE_CONFIG_DIR": str(config), "REPLAY_LOG": str(log)})

        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual({formerly.STATE_DIRNAME, "vibecode-bestway"}, set(log.read_text().split()))


class TestWorkersFitTheMachine(unittest.TestCase):
    def test_one_worker_a_cpu_where_memory_holds_them(self):
        replay = _replay_module()
        self.assertEqual(24, replay.workers(24, 0))
        self.assertEqual(4, replay.workers(4, 64 * 1024 * 1024))

    def test_fewer_where_memory_would_not_hold_them(self):
        replay = _replay_module()
        self.assertEqual(3, replay.workers(24, int(replay.WORKER_KB * 3 / replay.MEMORY_SHARE) + 1))
        self.assertEqual(1, replay.workers(24, 1))


if __name__ == "__main__":
    unittest.main()
