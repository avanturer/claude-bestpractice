"""Under lite the hooks that run on every batch and every turn cost the interpreter's start and no more,
and a start says nothing of cards (decision 0197).

Measured in ror2_mods on Windows, lite, 06-08.12.2026: `pr-opened` ran 2,290 times at PostToolBatch, a
median 0.3 s each, 12.5 minutes, in a chat that opened no pull request; the Stop gate ran 41 times and judged
nothing; a resume's SessionStart took 10.2 s. And every start and every restore under lite carried a card left
from full ("NEXT: 0004 …") and "this session held no card", where lite keeps none (card 0236).

A batch with no edit leaves `pr-opened` before the library loads, under either profile: nothing it does is
about one. A lite Stop leaves before it when this chat has no agent tree on disk, the one thing a lite turn
still owes (decision 0077); with one it goes on as before. A start or resume under lite runs none of the card
work and takes no baseline a resumed record already has. Full says and does what it did.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import BIN, git, sid, stub_program
from test_lite_keeps_the_pipeline_and_drops_the_time_costs import LiteCase, context_of

from vibecode_bestway import config, editcheck, plan, quick, store

SILENT = json.dumps({"continue": True, "suppressOutput": True})
# What may load before a hook that has nothing to do leaves: the package itself, the handover to a newer
# installed copy (decision 0102) and the reader of the event.
# `formerly` holds names and nothing else: the handover reads the environment by both.
BEFORE_THE_LIBRARY = {"vibecode_bestway", "vibecode_bestway.upgrade", "vibecode_bestway.hostos",
                      "vibecode_bestway.quick", "vibecode_bestway.formerly"}
CARD_WORDS = ("NEXT:", "IN FLIGHT:", "PAUSED:", "this session holds", "held no card", "CARD-MARK",
              "The work this window was doing")


def loaded(proc: subprocess.CompletedProcess) -> set[str]:
    """The plugin's modules a run imported, read off `-X importtime`."""
    found = set()
    for line in proc.stderr.splitlines():
        if line.startswith("import time:"):
            name = line.rsplit("|", 1)[-1].strip()
            if name.startswith("vibecode_bestway"):
                found.add(name)
    return found


class HooksCase(LiteCase):

    def timed(self, name: str, event: dict, cwd: Path | None = None) -> subprocess.CompletedProcess:
        where = cwd or self.repo
        return subprocess.run([sys.executable, "-X", "importtime", str(BIN / name)],
                              input=json.dumps({"cwd": str(where), **event}), capture_output=True,
                              text=True, cwd=str(where), timeout=120)

    def batch(self, *calls: dict) -> dict:
        return {"session_id": "S", "hook_event_name": "PostToolBatch", "tool_calls": list(calls)}

    def turn_ends(self, session: str = "S") -> dict:
        return {"session_id": session, "hook_event_name": "Stop", "stop_hook_active": False,
                "last_assistant_message": "done"}


class TestABatchWithNoEdit(HooksCase):

    def test_it_leaves_before_the_library_under_lite_and_under_full(self):
        shell = {"tool_name": "Bash", "tool_input": {"command": "ls"}, "tool_response": {"stdout": ""}}
        for profile in ("full", "lite"):
            getattr(self, profile)()
            proc = self.timed("pr-opened", self.batch(shell, {"tool_name": "Read", "tool_input": {}}))
            self.assertEqual(0, proc.returncode, proc.stderr[-2000:])
            self.assertEqual(SILENT, proc.stdout, profile)
            self.assertEqual(set(), loaded(proc) - BEFORE_THE_LIBRARY, profile)

    def test_a_batch_with_an_edit_is_read_by_the_library_as_before(self):
        self.lite()
        target = self.repo / "src" / "app.py"
        self.write("src/app.py", "x = 1\n")
        edit = {"tool_name": "Edit", "tool_input": {"file_path": str(target), "old_string": "1",
                                                     "new_string": "2"}, "tool_response": {}}
        proc = self.timed("pr-opened", self.batch(edit))
        self.assertEqual(0, proc.returncode, proc.stderr[-2000:])
        self.assertIn("vibecode_bestway.editcheck", loaded(proc))

    def test_an_event_of_one_call_is_read_by_the_library_as_before(self):
        self.lite()
        proc = self.timed("pr-opened", {"session_id": "S", "hook_event_name": "PostToolUse",
                                        "tool_name": "TaskStop", "tool_input": {}, "tool_response": {}})
        self.assertEqual(0, proc.returncode, proc.stderr[-2000:])
        self.assertIn("vibecode_bestway.hookio", loaded(proc))

    def test_the_edit_tools_are_the_ones_the_linter_reads(self):
        self.assertEqual(editcheck.EDIT_TOOLS, quick.EDIT_TOOLS)


class TestTheStopUnderLite(HooksCase):

    def test_with_no_agent_tree_it_leaves_before_the_library(self):
        self.lite()
        self.started()
        proc = self.timed("evidence-gate-after-the-turn", self.turn_ends())
        self.assertEqual(0, proc.returncode, proc.stderr[-2000:])
        self.assertEqual(SILENT, proc.stdout)
        self.assertEqual(set(), loaded(proc) - BEFORE_THE_LIBRARY)

    def test_another_chats_tree_is_none_of_this_turns(self):
        self.lite()
        self.started()
        self.an_agents_tree("agent-other", chat="O")
        proc = self.timed("evidence-gate-after-the-turn", self.turn_ends())
        self.assertEqual(SILENT, proc.stdout)
        self.assertEqual(set(), loaded(proc) - BEFORE_THE_LIBRARY)

    def test_a_spent_agents_tree_still_goes_after_the_turn(self):
        git(["update-ref", "refs/remotes/origin/main", "HEAD"], self.repo)
        self.lite()
        self.started()
        tree = self.an_agents_tree("agent-a1b2")
        proc = self.timed("evidence-gate-after-the-turn", self.turn_ends())
        self.assertEqual(0, proc.returncode, proc.stderr[-2000:])
        self.assertFalse(tree.exists(), proc.stdout + proc.stderr[-2000:])

    def test_under_full_the_stop_loads_the_gate_as_before(self):
        self.started()
        proc = self.timed("evidence-gate-after-the-turn", self.turn_ends())
        self.assertIn("vibecode_bestway.hookio", loaded(proc))


class TestTheProfileReadEarly(HooksCase):

    def test_it_is_the_profile_config_reads_in_the_main_checkout_and_in_a_tree(self):
        self.lite()
        tree = self.an_agents_tree("agent-reader")
        for where in (self.repo, self.repo / "src", tree):
            where.mkdir(parents=True, exist_ok=True)
            common = quick.common_dir(str(where))
            self.assertEqual(Path(common).resolve(), self.ctx().common_dir.resolve(), where)
            self.assertTrue(quick.lite(common), where)
        self.full()
        self.assertFalse(quick.lite(quick.common_dir(str(tree))))

    def test_outside_a_repository_it_is_not_lite_and_a_torn_file_is(self):
        self.assertEqual("", quick.common_dir(str(Path(self.repo).anchor)))
        self.assertFalse(quick.lite(""))
        store.ensure_dir(store.tier_b(self.ctx()))
        store.tier_b(self.ctx(), config.PROFILE_FILE).write_text('{"profile": "fu', encoding="utf-8")
        self.assertTrue(quick.lite(quick.common_dir(str(self.repo))))
        self.assertEqual(config.LITE, config.profile(self.ctx()))

    def test_only_a_clone_pinned_full_runs_full(self):
        # Card 0266: lite is the default since 3.6.0. A clone with no profile.json, one that does
        # not parse, or one naming anything but "full" runs lite; fuddy and the plugin's own
        # repository are pinned by `vbw profile full`. The fixture pins full, so unpin first.
        kept = store.tier_b(self.ctx(), config.PROFILE_FILE)
        common = quick.common_dir(str(self.repo))
        for text, wanted in ((None, config.LITE), ('{"profile": "full"}', config.FULL),
                             ('{"profile": "lite"}', config.LITE), ('{"profile": "FULL"}', config.LITE),
                             ('["full"]', config.LITE), ("full", config.LITE), ("", config.LITE)):
            kept.unlink(missing_ok=True)
            if text is not None:
                store.ensure_dir(kept.parent)
                kept.write_text(text, encoding="utf-8")
            self.assertEqual(wanted, config.profile(self.ctx()), text)
            self.assertEqual(wanted == config.LITE, quick.lite(common), text)

    def test_json_nested_past_its_bound_is_left_to_the_library(self):
        deep = "[" * 100_000 + "]" * 100_000
        self.assertIsNone(quick._loads(deep))
        self.assertEqual({"a": "[[[{{{"}, quick._loads('{"a": "[[[{{{"}'))
        proc = self.timed("pr-opened", {"session_id": "S", "hook_event_name": "PostToolBatch",
                                        "tool_calls": [{"tool_name": "Bash", "tool_input": deep}]})
        self.assertNotIn("Traceback", proc.stderr)

    def test_its_names_are_the_librarys(self):
        self.assertEqual((config.PROFILE_FILE, config.PROFILE, config.LITE, config.FULL),
                         (quick.PROFILE_FILE, quick.PROFILE, quick.LITE, quick.FULL))
        self.assertEqual(store.TIER_B_DIRNAME, quick.TIER_B_DIRNAME)


@unittest.skipIf(os.name == "nt", "the git stub is a shell script")
class TestTheStartsCost(HooksCase):

    def setUp(self) -> None:
        super().setUp()
        self.log = Path(self.tmp) / "git.log"
        stubs = Path(self.tmp) / "stubs"
        stubs.mkdir()
        stub_program(stubs, "git", f'#!/bin/sh\necho "$*" >> "{self.log}"\nexec "{shutil.which("git")}" "$@"\n')
        self.env = {**os.environ, "PATH": f"{stubs}{os.pathsep}{os.environ.get('PATH', '')}"}

    def ran(self, source: str) -> list[str]:
        self.log.unlink(missing_ok=True)
        proc = self.run_hook("session-start", {"session_id": "S", "hook_event_name": "SessionStart",
                                               "source": source}, env=self.env)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_a_resume_takes_no_new_baseline_under_either_profile(self):
        self.write("src/dirty.py", "x = 1\n")
        for profile in ("full", "lite"):
            getattr(self, profile)()
            self.ran("startup")
            self.assertEqual([], [line for line in self.ran("resume") if line.startswith("stash create")], profile)

    def test_under_lite_the_start_runs_none_of_the_card_work(self):
        plan.add(self.ctx(), "Queued under full CARD-MARK")
        self.ran("startup")
        under_full = self.ran("startup")
        self.lite()
        under_lite = self.ran("startup")
        listed = [line for line in under_lite if line.startswith("worktree list")]
        self.assertLessEqual(len(listed), 4, under_lite)
        self.assertLess(len(under_lite), len(under_full) - 5, (under_lite, under_full))
        self.assertEqual([], [line for line in under_lite if "vibecode-bestway/plan" in line])


class ACardLeftFromFull(LiteCase):

    def setUp(self) -> None:
        super().setUp()
        self.started()
        ctx = self.ctx()
        held = plan.add(ctx, "Held CARD-MARK", paths=["src/app.py"], done_when="DONE-MARK")
        plan.claim(ctx, held.id, sid(self.repo, "S"), ctx.branch)
        plan.add(ctx, "Queued CARD-MARK")
        other = plan.add(ctx, "Another's CARD-MARK", paths=["src/other.py"], done_when="DONE-MARK")
        plan.claim(ctx, other.id, sid(self.repo, "O"), ctx.branch)
        self.assertEqual(["doing", "doing"], [card.state for card in plan.load_all(ctx) if card.owner],
                         "precondition: both cards are held")
        self.asked("the ask of S")

    def compacted(self) -> tuple[str, str]:
        """What PreCompact told the summary, and what the start after it put back."""
        event = {"session_id": "S", "hook_event_name": "PreCompact", "trigger": "auto"}
        told = self.gate("checkpoint", event)
        self.assertEqual(0, told.returncode, told.stderr)
        back = self.run_hook("session-start", {"session_id": "S", "hook_event_name": "SessionStart",
                                               "source": "compact"})
        self.assertEqual(0, back.returncode, back.stderr)
        return told.stdout, context_of(back)


class TestTheBoardAndTheRestoreUnderLite(ACardLeftFromFull):

    def test_under_lite_no_card_is_said_at_a_start_or_after_a_compaction(self):
        self.lite()
        said = self.started()
        told, restored = self.compacted()
        self.assertIn("RESTORED AFTER COMPACTION", restored)
        self.assertIn("the ask of S", restored)
        for text in (said, told, restored):
            self.assertEqual([], [word for word in CARD_WORDS if word in text], text)
        self.assertNotIn("card", told)

    def test_under_lite_the_cards_from_full_are_left_as_they_were(self):
        before = {card.id: (card.state, card.owner) for card in plan.load_all(self.ctx())}
        self.lite()
        self.started()
        self.assertEqual(before, {card.id: (card.state, card.owner) for card in plan.load_all(self.ctx())})

    def test_under_full_they_are_said_as_before(self):
        said = self.started()
        told, restored = self.compacted()
        self.assertIn("this session holds", said)
        self.assertIn("NEXT:", said)
        self.assertIn("CLAIMED BY THIS SESSION", restored)
        self.assertIn("task card", told)


if __name__ == "__main__":
    unittest.main()
