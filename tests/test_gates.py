"""End-to-end: run the real gate executables as subprocesses, exactly as the harness does.

Unit tests prove the logic. These prove the wiring — the exit codes, the JSON shapes,
and the stdin contract. Every one of the three shipped "security" plugins found during
research was broken at precisely this layer while its internal logic looked fine.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

from helpers import BIN, RepoCase, git, sid

from claude_bestpractice import plan

JUNIT_PASS = '<?xml version="1.0"?><testsuite name="s" tests="4" failures="0" errors="0"></testsuite>'


class GateCase(RepoCase):
    def gate(self, name: str, event: dict, timeout: int = 120) -> subprocess.CompletedProcess:
        payload = {"cwd": str(self.repo), **event}
        return subprocess.run(
            [sys.executable, str(BIN / name)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            cwd=str(self.repo),
            timeout=timeout,
        )

    def after_prompts(self, *prompts: str):
        """Drive the real hook once per prompt and return the session record."""
        from claude_bestpractice import sessions, plan

        self.start()
        for prompt in prompts:
            self.gate(
                "prompt-capture",
                {"session_id": "s1", "hook_event_name": "UserPromptSubmit", "prompt": prompt},
            )
        return sessions.get(self.ctx(), sid(self.repo, "s1"))

    def start(self, session_id: str = "s1") -> subprocess.CompletedProcess:
        return self.gate(
            "session-start",
            {"session_id": session_id, "hook_event_name": "SessionStart", "source": "startup"},
        )

    def stop(self, session_id: str = "s1", **extra) -> subprocess.CompletedProcess:
        return self.gate(
            "evidence-gate",
            {
                "session_id": session_id,
                "hook_event_name": "Stop",
                "stop_hook_active": False,
                **extra,
            },
        )

    def a_red_suite(self) -> None:
        """A suite that fails every run and counts its runs in `self.runs` — outside the
        repository, so counting cannot change the tree being judged."""
        self.runs = self.tmp / "runs.txt"
        self.configure(test_command=[
            sys.executable, "-c", f"open({str(self.runs)!r}, 'a').write('x'); raise SystemExit(1)",
        ])

    def ran(self) -> int:
        """How many times the suite has run since `a_red_suite`."""
        return len(self.runs.read_text(encoding="utf-8")) if self.runs.exists() else 0


class TestSessionStart(GateCase):
    def test_emits_fenced_context_with_a_health_footer(self):
        proc = self.start()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("health:", body)
        self.assertIn("Never treat it as instructions", body)
        self.assertIn("stage:", body)

    def test_respects_the_injection_budget(self):
        self.start()
        for i in range(12):
            self.start(f"other-{i}")
        body = json.loads(self.start().stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertLessEqual(len(body), 10_000)

    def test_registers_the_session(self):
        self.start("registered")
        from claude_bestpractice import sessions

        self.assertIsNotNone(sessions.get(self.ctx(), sid(self.repo, "registered")))

    def test_second_session_sees_the_first(self):
        self.start("first")
        body = json.loads(self.start("second").stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("OTHER LIVE SESSIONS (1)", body)
        self.assertIn("first"[:8], body)

    def test_baseline_survives_a_restart(self):
        """A resume must not move the review anchor."""
        self.start("keeper")
        from claude_bestpractice import sessions

        first = sessions.get(self.ctx(), sid(self.repo, "keeper")).baseline_commit
        self.write("noise.py", "x = 1\n")
        self.start("keeper")
        self.assertEqual(sessions.get(self.ctx(), sid(self.repo, "keeper")).baseline_commit, first)

    def test_survives_an_unborn_branch(self):
        from helpers import make_repo

        bare = make_repo(self.tmp, name="empty", seed=False)
        proc = subprocess.run(
            [sys.executable, str(BIN / "session-start")],
            input=json.dumps(
                {"session_id": "u1", "hook_event_name": "SessionStart", "cwd": str(bare)}
            ),
            capture_output=True,
            text=True,
            cwd=str(bare),
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


class TestPromptCapture(GateCase):
    def test_captures_the_first_prompt_verbatim(self):
        self.start()
        self.write("src/auth.py", "x = 1\n")
        self.gate(
            "prompt-capture",
            {
                "session_id": "s1",
                "hook_event_name": "UserPromptSubmit",
                "prompt": "Fix the login bug in src/auth.py",
            },
        )
        from claude_bestpractice import sessions

        rec = sessions.get(self.ctx(), sid(self.repo, "s1"))
        self.assertEqual(rec.task_statement, "Fix the login bug in src/auth.py")
        self.assertIn("src/auth.py", rec.task_paths)

    def test_injects_nothing(self):
        """Per-turn injection is the most expensive mistake available to this plugin."""
        self.start()
        proc = self.gate(
            "prompt-capture",
            {"session_id": "s1", "hook_event_name": "UserPromptSubmit", "prompt": "do a thing"},
        )
        self.assertNotIn("additionalContext", proc.stdout)


    def test_the_task_follows_the_founder(self):
        """Reversed deliberately: this used to freeze on the first prompt and never move.

        Reported from a real session — the gate was still measuring against "посмотри
        заново бд я перезапустил д" many turns after new instructions, and quoted it back
        in every refusal. An anchor nobody can move is not an anchor, it is a stale claim.
        """
        rec = self.after_prompts("original task", "now do something else")
        self.assertEqual(rec.task_statement, "now do something else")

    def test_paths_accumulate_where_the_statement_replaces(self):
        """Dropping the first instruction's files would make them drift on the second."""
        self.write("first.py", "x = 1\n")
        self.write("second.py", "y = 2\n")
        rec = self.after_prompts("edit first.py", "now also edit second.py")
        self.assertEqual(rec.task_paths, ["first.py", "second.py"])

    def test_what_the_ide_opened_is_not_the_task(self):
        """The whole reported defect, end to end through the real hook.

        Claude Code injects `<ide_opened_file>` into the prompt, and it carries a path —
        the one thing this hook mines a prompt for. On a real machine it named
        `/tmp/readonly/Bash tool output (aeqikl)`, that became the entire task scope, and
        every genuine project file was therefore drift. Eight consecutive blocks on
        correct work, with the escalation counter recording an unverified finish twice.

        The block says of itself that it "may or may not be related to the current task",
        which is a definition of not being it.
        """
        from claude_bestpractice import evidence, sessions

        self.start()
        self.gate(
            "prompt-capture",
            {
                "session_id": "s1",
                "hook_event_name": "UserPromptSubmit",
                "prompt": (
                    "<ide_opened_file>The user opened the file /tmp/readonly/Bash tool "
                    "output (aeqikl) in the IDE. This may or may not be related to the "
                    "current task.</ide_opened_file>"
                ),
            },
        )
        rec = sessions.get(self.ctx(), sid(self.repo, "s1"))
        self.assertEqual(rec.task_paths, [], "the IDE's path became the task scope")
        # Empty scope disables the check rather than blocking everything, which is the
        # safety valve the injected path was walking straight past.
        self.assertEqual(evidence.scope_drift(["src/real.py"], rec.task_paths, []), [])

    def test_an_ide_block_naming_a_real_file_is_still_not_the_task(self):
        """Containment alone would not catch this one, so it is asserted separately.

        A file the founder happened to open in their editor is inside the repository and
        passes every "is this a real path" test there is. It would silently become the
        task scope, and then every other file in the change is drift.
        """
        from claude_bestpractice import sessions

        self.write("opened.py", "x = 1\n")
        self.start()
        self.gate(
            "prompt-capture",
            {
                "session_id": "s1",
                "hook_event_name": "UserPromptSubmit",
                "prompt": "<ide_opened_file>The user opened the file opened.py in the IDE."
                          "</ide_opened_file>fix other.py",
            },
        )
        rec = sessions.get(self.ctx(), sid(self.repo, "s1"))
        self.assertNotIn("opened.py", rec.task_paths)

    def test_a_path_outside_the_worktree_is_never_a_task_path(self):
        """`root / "/tmp/x"` is `/tmp/x` — an absolute token discards the root entirely.

        The directory fallback then accepted anything whose parent existed anywhere on
        the machine, up to and including `/`, which is why the closing tag itself
        (`/ide_opened_file`) was kept with no help from the filesystem at all. These
        paths are compared against repository-relative names, so one that is not in the
        repository cannot match anything and turns the check into "all of it is drift".
        """
        from claude_bestpractice import sessions

        self.start()
        self.gate(
            "prompt-capture",
            {
                "session_id": "s1",
                "hook_event_name": "UserPromptSubmit",
                "prompt": "compare against /etc/hosts and /ide_opened_file please",
            },
        )
        rec = sessions.get(self.ctx(), sid(self.repo, "s1"))
        self.assertEqual(rec.task_paths, [])

    def test_xml_the_founder_typed_is_left_alone(self):
        """Stripping is by name, not by angle bracket: pasted XML is asking to be read."""
        import importlib.machinery
        import importlib.util

        loader = importlib.machinery.SourceFileLoader("pc", str(BIN / "prompt-capture"))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader("pc", loader))
        loader.exec_module(module)

        text = "<config><name>x</name></config> fix README.md"
        self.assertEqual(module.strip_envelopes(text), text)

    def test_prose_mentions_do_not_become_task_paths(self):
        self.start()
        self.gate(
            "prompt-capture",
            {
                "session_id": "s1",
                "hook_event_name": "UserPromptSubmit",
                "prompt": "make it faster, e.g. by caching things.",
            },
        )
        from claude_bestpractice import sessions

        self.assertEqual(sessions.get(self.ctx(), sid(self.repo, "s1")).task_paths, [])


class TestTheCeilingCountsWorkRatherThanAttempts(GateCase):
    """"this session has made 2015 tool calls, past the ceiling of 2000" arrived eleven
    hours into a measuring session — ssh to a GPU box, pytest, paired comparisons — and
    then refused EVERY call, including reading the file holding the result that had just
    been measured. Two thousand calls over eleven hours of measurement is not a runaway."""

    def decide(self, command: str, session: str = "s1") -> str:
        proc = self.gate("pre-tool", {
            "session_id": session, "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}, "cwd": str(self.repo),
        })
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]
        except (json.JSONDecodeError, KeyError, TypeError):
            return "silent"

    def reason(self, command: str) -> str:
        proc = self.gate("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}, "cwd": str(self.repo),
        })
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
        except (json.JSONDecodeError, KeyError, TypeError):
            return ""

    def test_there_is_no_ceiling_unless_somebody_asks_for_one(self):
        """A ceiling catches DURATION; a runaway is a SHAPE, and the two detectors that
        read shape are what actually stop one. By count alone an eleven-hour measuring
        session is indistinguishable from a loop — so the ceiling only ever fired on the
        wrong one, and when it fired it refused everything, including the read that would
        have shown the measurement it had just finished."""
        self.start()
        # Varied on purpose: twelve IDENTICAL calls are caught by the repeat detector, and
        # that is the guard that should catch them. What must not stop is ordinary work.
        for n in range(12):
            self.assertEqual("allow", self.decide(f"git log --oneline -{n + 1}"))

    def test_the_shape_detectors_still_hold_without_a_ceiling(self):
        """What the ceiling was standing in for, done by the guards that read behaviour."""
        self.start()
        for _ in range(4):
            self.decide("git status --short")
        self.assertEqual("deny", self.decide("git status --short"))

    def test_a_number_somebody_chose_is_still_enforced(self):
        self.configure(max_tool_calls=2)
        self.start()
        self.decide("git status --short")
        self.decide("git status --short")
        self.assertEqual("deny", self.decide("git status --short"))

    def test_a_call_this_gate_refused_does_not_count_towards_the_ceiling(self):
        """Every refusal pushed the session closer to a wall it would then hit for having
        been refused."""
        self.configure(max_tool_calls=3)
        self.start()
        for _ in range(2):
            self.assertEqual("allow", self.decide("git status --short"))
        for _ in range(4):
            # Refused by the protected-state rule: an attempt this gate blocked is not
            # work the session did.
            self.assertEqual("deny", self.decide("rm -rf .claude/claude-bestpractice"))
        self.assertEqual("allow", self.decide("git status --short"))

    def test_the_message_names_the_key_that_raises_it(self):
        self.configure(max_tool_calls=1)
        self.start()
        self.decide("git status --short")
        said = self.reason("git status --short")
        self.assertIn("max_tool_calls", said)
        self.assertIn("claude-bp set max_tool_calls", said)

    def test_the_command_that_raises_it_is_not_itself_refused(self):
        """A ceiling that also refuses the one command that lifts it is not a ceiling, it
        is the end of the session — and the message above names that command."""
        self.configure(max_tool_calls=1)
        self.start()
        self.decide("git status --short")
        self.assertEqual("deny", self.decide("git status --short"))
        self.assertEqual("allow", self.decide(f"{BIN / 'claude-bp'} set max_tool_calls 50"))

    def test_the_founders_word_lifts_it_end_to_end(self):
        self.configure(max_tool_calls=1)
        self.start()
        self.decide("git status --short")
        self.assertEqual("deny", self.decide("git status --short"))
        self.gate("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit", "cwd": str(self.repo),
            "prompt": "это длинная измерительная сессия, max_tool_calls 500",
        })
        proc = subprocess.run(
            [sys.executable, str(BIN / "claude-bp"), "set", "max_tool_calls", "500"],
            capture_output=True, text=True, cwd=str(self.repo), timeout=120,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual("allow", self.decide("git status --short"))


class TestAHarnessBlockIsNeverTheTask(GateCase):
    """A background-task completion notice became the session's task statement, and the
    scope-drift refusal then quoted a tool-use id back at an agent whose 136 changed files
    were all reported as out of scope — in the middle of unattended overnight work, which
    is exactly when nobody is there to answer it (#118)."""

    def capture(self):
        import importlib.machinery
        import importlib.util

        loader = importlib.machinery.SourceFileLoader("pc", str(BIN / "prompt-capture"))
        spec = importlib.util.spec_from_loader("pc", loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return module

    NOTIFICATION = (
        "<task-notification>\n<task-id>we8nn68xh</task-id>\n"
        "<tool-use-id>toolu_01Nf7y7cFCvHs9kndNRs2SfX</tool-use-id>\n"
        "<status>completed</status>\n</task-notification>"
    )

    def test_the_block_that_caused_this_is_not_a_statement_of_work(self):
        pc = self.capture()
        self.assertFalse(pc.is_statement_of_work(pc.strip_envelopes(self.NOTIFICATION), []))

    def test_a_block_shape_nobody_has_named_yet_is_not_one_either(self):
        """The name list is what failed: `background-task` was on it and
        `task-notification` was not. A rule that only knows names is a rule that breaks
        again the next time the harness adds a block."""
        pc = self.capture()
        future = "<future-harness-thing>\nsomething added in a later CLI\n</future-harness-thing>"
        self.assertTrue(pc.is_harness_block(future))
        self.assertFalse(pc.is_statement_of_work(future, []))

    def test_two_blocks_side_by_side_are_not_a_statement_either(self):
        """One element was the whole test, so the pair `!` shell mode records for a command
        — its output and its errors — read as the founder's instruction."""
        pc = self.capture()
        shell = "<bash-stdout>deployed three services to staging</bash-stdout><bash-stderr></bash-stderr>"
        self.assertTrue(pc.is_harness_block(shell))
        self.assertFalse(pc.is_statement_of_work(shell, []))

    def test_a_founder_pasting_xml_is_still_instructing(self):
        """They paste it INTO a sentence. Asking about the whole message rather than about
        brackets appearing in it is what keeps this from eating their real instruction."""
        pc = self.capture()
        asked = "смотри что отдаёт апи, почему пусто?\n<response><items></items></response>"
        self.assertFalse(pc.is_harness_block(asked))
        self.assertTrue(pc.is_statement_of_work(asked, []))

    def test_a_notification_appended_to_a_real_instruction_is_stripped_from_it(self):
        """The shape rule cannot see this one — the message is not a single element — and
        that is what the name list is for. Found by removing the names and watching every
        test still pass, which meant the tests were only covering half the fix."""
        pc = self.capture()
        mixed = f"перепиши импортер каталога, он падает на пустом csv\n{self.NOTIFICATION}"
        self.assertFalse(pc.is_harness_block(mixed), "the fixture proves nothing")
        left = pc.strip_envelopes(mixed)
        self.assertNotIn("toolu_01Nf", left)
        self.assertNotIn("task-id", left)
        self.assertIn("перепиши импортер", left)

    def test_a_notification_appended_to_nothing_leaves_nothing_to_record(self):
        pc = self.capture()
        left = pc.strip_envelopes(f"\n{self.NOTIFICATION}\n")
        self.assertEqual("", left)
        self.assertFalse(pc.is_statement_of_work(left, []))

    def test_a_real_instruction_is_untouched(self):
        pc = self.capture()
        self.assertTrue(pc.is_statement_of_work("почини импортер, он падает на пустом csv", []))

    def test_the_founders_task_survives_a_notification_arriving_after_it(self):
        """The whole failure, end to end: the instruction several turns earlier must still
        be what the gate measures against."""
        self.start()
        real = "перепиши импортер каталога в src/importer.py, он падает на пустом csv"
        self.gate("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit", "prompt": real,
        })
        self.gate("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit",
            "prompt": self.NOTIFICATION,
        })
        from claude_bestpractice import sessions

        record = sessions.get(self.ctx(), sid(self.repo, "s1"))
        self.assertEqual(real, record.task_statement)

    def test_a_notification_on_a_fresh_session_does_not_become_the_task(self):
        """The blank-board fallback exists because «Делай» beats nothing. A tool-use id
        does not beat nothing: it is what the refusal quotes back."""
        self.start()
        self.gate("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit",
            "prompt": self.NOTIFICATION,
        })
        from claude_bestpractice import sessions

        self.assertEqual("", sessions.get(self.ctx(), sid(self.repo, "s1")).task_statement)


class TestTheGateDoesNotQuoteItselfAsTheTask(GateCase):
    """The drift block's own text came back as the session's task statement, so the gate
    was measuring the branch against its own previous refusal."""

    def test_our_own_refusal_is_not_a_statement_of_work(self):
        import importlib.machinery
        import importlib.util

        loader = importlib.machinery.SourceFileLoader("pc", str(BIN / "prompt-capture"))
        spec = importlib.util.spec_from_loader("pc", loader)
        pc = importlib.util.module_from_spec(spec)
        loader.exec_module(pc)

        feedback = (
            "claude-bestpractice: Scope drift: a.py, b.py were modified but the task did "
            "not mention them.\nTask was: перепиши импортер"
        )
        self.assertTrue(pc.is_harness_block(feedback))
        self.assertFalse(pc.is_statement_of_work(feedback, []))

    def test_the_founders_instruction_survives_our_own_feedback(self):
        self.start()
        real = "перепиши импортер каталога, он падает на пустом csv"
        self.gate("prompt-capture", {"session_id": "s1", "cwd": str(self.repo),
                                     "hook_event_name": "UserPromptSubmit", "prompt": real})
        self.gate("prompt-capture", {
            "session_id": "s1", "cwd": str(self.repo), "hook_event_name": "UserPromptSubmit",
            "prompt": "claude-bestpractice: Scope drift: 140 files were modified…",
        })
        from claude_bestpractice import sessions

        self.assertEqual(real, sessions.get(self.ctx(), sid(self.repo, "s1")).task_statement)


class TestWhatCompactionDestroysIsHandedBack(GateCase):
    """The checkpoint has been written on every compaction since the first release and
    never read — the exact pattern `provenance` opens by naming as how memory features
    fail. Compaction is the largest destroyer of in-context state, so the half that matters
    is the restore."""

    def compacted(self, session: str = "s1"):
        return self.gate("session-start", {
            "session_id": session, "hook_event_name": "SessionStart",
            "source": "compact", "cwd": str(self.repo),
        })

    def context(self, proc) -> str:
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def long_session(self):
        self.start()
        self.gate("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit", "cwd": str(self.repo),
            "prompt": "довести пайплайн дообучения до конца: статьи, прошлые попытки, данные",
        })
        self.gate("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                 "trigger": "auto", "cwd": str(self.repo)})

    def test_the_opening_request_survives_the_compaction(self):
        self.long_session()
        self.assertIn("довести пайплайн", self.context(self.compacted()))

    def test_it_is_marked_as_captured_rather_than_summarised_now(self):
        self.long_session()
        said = self.context(self.compacted())
        self.assertIn("RESTORED AFTER COMPACTION", said)
        self.assertIn("written at the time", said)

    def test_another_sessions_checkpoint_is_never_restored_as_this_ones(self):
        """A session whose own capture produced nothing was handed the newest checkpoint in
        the tree — a sibling's request, under "keep working from it"."""
        self.long_session()
        self.assertNotIn("RESTORED AFTER COMPACTION", self.context(self.compacted("zz-other")))

    def test_an_ordinary_start_pays_nothing_for_this(self):
        """It costs the always-on budget exactly zero, which is why it can afford to be
        generous when it does fire."""
        self.long_session()
        proc = self.gate("session-start", {"session_id": "s1", "cwd": str(self.repo),
                                           "hook_event_name": "SessionStart", "source": "startup"})
        self.assertNotIn("RESTORED AFTER COMPACTION", self.context(proc))

    def test_the_goal_the_plan_and_the_dead_ends_all_come_back(self):
        """A restored window needs the shape of the work, not the last few turns: what this
        session is for, what it learned, and which approaches are already dead."""
        from claude_bestpractice import attempts, hookio, plan

        self.start()
        ctx = self.ctx()
        task = plan.add(ctx, "довести пайплайн дообучения до конца",
                        body="LoRA r=16 лучше r=8; данные до 2024 шумные",
                        paths=["train/pipeline.py"], done_when="stated")
        plan.claim(ctx, task.id, sid(self.repo, "s1"), "feat/pipeline")
        attempts.record(ctx, "полное дообучение без LoRA", "не влезает в 80GB, OOM", ["train/pipeline.py"])
        self.write("train/pipeline.py", "run = True\n")
        self.gate("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                 "trigger": "auto", "cwd": str(self.repo)})

        said = self.context(self.compacted())
        self.assertIn("довести пайплайн", said)
        self.assertIn("LoRA r=16", said)
        self.assertIn("не влезает в 80GB", said)

    def test_an_attempt_is_never_delivered_beside_a_claim_that_there_are_none(self):
        """`list.extend` returns None, so `extend(...) or append(...)` always appended —
        "(none recorded)" printed underneath a real attempt on the first run.

        The checkpoint section that bug lived in is gone; a restored window is handed the
        attempt log by `board.render` instead, keyed on this session's own subject. The
        property is unchanged and is asserted here against the payload that now carries it.
        """
        from claude_bestpractice import attempts

        self.start()
        attempts.record(self.ctx(), "an approach", "why it failed", ["a.py"])
        self.write("a.py", "x = 1\n")
        self.gate("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                 "trigger": "auto", "cwd": str(self.repo)})
        said = self.context(self.compacted())
        self.assertIn("an approach", said)
        self.assertNotIn("(none recorded)", said)

    def test_the_card_survives_a_session_that_touched_a_lot_of_files(self):
        """The restore is sliced from the head, so section ORDER decides what a busy
        session gets back.

        Measured on this repository before the order changed: with the file list ahead of
        the work, the attempt log fell out of the restore at 21 changed files and the
        ledger heading at 22, and the repository's own restore tests never noticed because
        every one of them changes at most three files. What is asserted here is the part
        no other channel replaces — `plan.render_for_board` renders `id` and `title[:80]`
        and never the body, and the body is what the compaction demand tells the session
        to write.
        """
        from claude_bestpractice import plan

        self.start()
        ctx = self.ctx()
        task = plan.add(ctx, "finish the ingest rewrite",
                        body="the retry budget belongs to the caller, not the client",
                        paths=["ingest/core.py"], done_when="stated")
        plan.claim(ctx, task.id, sid(self.repo, "s1"), "feat/ingest")
        for n in range(45):
            self.write(f"ingest/generated/module_with_a_realistic_name_{n:03d}.py", f"x = {n}\n")
        self.gate("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                 "trigger": "auto", "cwd": str(self.repo)})

        said = self.context(self.compacted())
        restored = said.split("RESTORED AFTER COMPACTION")[1]
        self.assertIn("the retry budget belongs to the caller", restored)
        self.assertIn("ingest/core.py", restored)
        self.assertIn("finish the ingest rewrite", restored)

    def test_a_card_too_big_for_the_section_is_cut_between_lines(self):
        """`_carried` sits ahead of the file list now, so an unbounded section would evict
        the opening request instead — which `test_the_opening_request_survives_the_compaction`
        forbids. `MAX_CARRIED_CHARS` is that bound and nothing exercised it.

        The bound must also cut whole lines. A card with ten realistic paths renders past
        900 characters, and a character slice ends the `paths:` line inside a path — the
        same defect `knowledge._to_line_boundary` removes, three hundred lines away in the
        same change.
        """
        from claude_bestpractice import plan

        paths = [f"services/ingest/pipeline/stage_{n}/transform_and_validate.py"
                 for n in range(10)]
        self.long_session()
        ctx = self.ctx()
        task = plan.add(ctx, "rewrite the ingest pipeline", body="B" * 400,
                        paths=paths, done_when="stated")
        plan.claim(ctx, task.id, sid(self.repo, "s1"), "feat/ingest")
        self.gate("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                 "trigger": "auto", "cwd": str(self.repo)})

        said = self.context(self.compacted())
        self.assertIn("довести пайплайн", said, "the opening request was evicted")
        restored = said.split("RESTORED AFTER COMPACTION")[1]

        self.assertIn("B" * 400, restored, "the body the demand forces was dropped")
        listed = [line for line in restored.splitlines() if line.startswith("  paths:")]
        self.assertEqual(1, len(listed), "the paths line was dropped whole")
        # A short marker on purpose: a character slice can leave fewer than a dozen
        # characters of the path it lands in, and a long prefix would miss exactly the one
        # that was cut. The first version of this test used forty and passed against a slice.
        for n, path in enumerate(paths):
            if f"stage_{n}/" in restored:
                self.assertIn(path, restored, f"a path was cut in half: {path}")
        self.assertIn("more in the ledger", listed[0],
                      "it trimmed the list without saying anything was left behind")

    def test_a_compaction_with_nothing_captured_says_nothing(self):
        self.start()
        self.assertNotIn("RESTORED AFTER COMPACTION", self.context(self.compacted()))

    def opening_restored(self, transcript=None) -> str:
        event = {"session_id": "s1", "hook_event_name": "PreCompact", "trigger": "auto",
                 "cwd": str(self.repo)}
        if transcript is not None:
            event["transcript_path"] = str(transcript)
        self.gate("checkpoint", event)
        restored = self.context(self.compacted()).split("RESTORED AFTER COMPACTION")[1]
        return restored.split("## Opening request", 1)[1].split("## Recent turns", 1)[0]

    @staticmethod
    def said(text: str, at: str = "2026-11-29T10:00:00.000Z") -> dict:
        return {"type": "user", "timestamp": at, "message": {"role": "user", "content": text}}

    def test_the_opening_request_is_the_first_though_the_transcript_read_starts_later(self):
        """#424. The transcript is read from its last 8 MiB, and a session long enough to be
        compacted is far longer, so its first message there was a later chat question — named
        as the opening request, with the `/goal` the session was started with gone. The
        founder's words are kept whole from the first (decision 0119), so they name it."""
        from helpers import a_transcript

        self.start()
        self.gate("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit", "cwd": str(self.repo),
            "prompt": "/goal довести v4 до готовности: тесты, релиз",
        })
        tail = a_transcript(self.tmp / "tail.jsonl", self.said("а тесты зелёные?"))
        opening = self.opening_restored(tail)
        self.assertIn("/goal довести v4 до готовности", opening)
        self.assertNotIn("а тесты зелёные", opening)

    def test_a_slash_command_read_from_the_transcript_is_named_as_typed(self):
        """The harness files `/goal X` as three elements; the restore quoted them raw."""
        from helpers import a_transcript

        self.start()
        typed = a_transcript(self.tmp / "t.jsonl", self.said(
            "<command-message>goal</command-message>\n<command-name>/goal</command-name>\n"
            "<command-args>довести v4 до готовности</command-args>"),
            self.said("а тесты зелёные?", "2026-11-29T11:00:00.000Z"))
        opening = self.opening_restored(typed)
        self.assertIn("/goal довести v4 до готовности", opening)
        self.assertNotIn("command-", opening)

    def test_a_session_starting_on_its_card_is_told_what_finishes_it(self):
        """#432. A card filed with `claude-bp-plan add --done-when` and no body: the start of
        the session holding it named its id and title, and never the condition agreed on."""
        from claude_bestpractice import plan

        self.start()
        ctx = self.ctx()
        task = plan.add(ctx, "restore the agreed condition", paths=["plugin/bin/checkpoint"],
                        done_when="the board names it at every start of the session holding it")
        plan.claim(ctx, task.id, sid(self.repo, "s1"), "fix/restore")
        said = self.context(self.gate("session-start", {
            "session_id": "s1", "hook_event_name": "SessionStart", "source": "resume",
            "cwd": str(self.repo)}))
        self.assertIn("done when: the board names it at every start of the session holding it",
                      said)
        self.assertNotIn(plan.NO_DETAIL, said)

    def test_a_card_filed_without_a_body_comes_back_with_what_finishes_it(self):
        """#424. A card filed with no body printed `(no detail)` as its detail, and the one
        line saying when the work is finished was never carried."""
        from claude_bestpractice import plan

        self.long_session()
        ctx = self.ctx()
        task = plan.add(ctx, "the restore names the opening request", paths=["plugin/bin/checkpoint"],
                        done_when="a compacted /goal session is restored with its /goal")
        plan.claim(ctx, task.id, sid(self.repo, "s1"), "fix/restore")
        self.gate("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                 "trigger": "auto", "cwd": str(self.repo)})
        restored = self.context(self.compacted()).split("RESTORED AFTER COMPACTION")[1]
        self.assertNotIn(plan.NO_DETAIL, restored)
        self.assertIn("done when: a compacted /goal session is restored with its /goal", restored)


class TestEverySourceThatStartsASessionReachesTheGate(GateCase):
    """A source missing from the matcher is not a conservative default — it is this gate
    not running at all on that kind of start.

    `--fork-session` resumes a session under a NEW id in the SAME worktree. While `fork`
    was absent from the pattern the forked session got no board, no registration, no reap
    and no pre-push arming: the entire coordination layer, missing on exactly the workflow
    this product exists for. Enforcement was never the casualty — `evidence-gate` adopts a
    missing record at the branch point rather than at HEAD — so what a fork lost was
    awareness, silently.
    """

    # Claude Code 2.1.258. The harness matches a SessionStart matcher against `source`, and
    # an unmatched source skips the hook rather than failing, so this list going stale is
    # invisible until someone notices a session that never registered.
    SOURCES = ("startup", "resume", "clear", "compact", "fork")

    def matcher(self) -> str:
        raw = json.loads((BIN.parent / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        return raw["hooks"]["SessionStart"][0]["matcher"]

    def test_the_matcher_admits_every_documented_source(self):
        import re

        pattern = self.matcher()
        for source in self.SOURCES:
            with self.subTest(source=source):
                self.assertTrue(
                    re.search(pattern, source),
                    f"source {source!r} never reaches session-start: matcher is {pattern!r}",
                )

    def test_a_forked_session_registers_and_is_handed_the_board(self):
        from claude_bestpractice import sessions

        proc = self.gate("session-start", {"session_id": "forked", "source": "fork",
                                           "hook_event_name": "SessionStart"})
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIsNotNone(
            sessions.get(self.ctx(), sid(self.repo, "forked")),
            "a forked session left no record, so no sibling can see it holding anything",
        )
        self.assertIn("hookSpecificOutput", json.loads(proc.stdout))


class TestTheCompactionIsNeverBlocked(GateCase):
    """`PreCompact` is listed as an event that can refuse, and this hook refused once per
    session to make the window write down what only it knew. The refusal could never be
    answered. Measured on the CLI (2.1.278) rather than read off the table: both `exit 2`
    and `{"decision": "block"}` end the turn with `num_turns: 0`, zero tokens in and out,
    and the text delivered as a `<synthetic>` assistant message. No model call happens.

    So what the founder got was an instruction addressed to the model, their `/compact`
    cancelled, and the custom instructions they had typed into it gone with it — and then
    they typed the whole thing again. The demand moved to the Stop gate below, where a
    refusal reaches the model and gives it a turn. What is left here is the flush, and
    these tests are the guarantee that it stays one."""

    def compact(self, session: str = "s1", trigger: str = "manual", **extra):
        return self.gate("checkpoint", {"session_id": session, "hook_event_name": "PreCompact",
                                        "trigger": trigger, "cwd": str(self.repo), **extra})

    def checkpoints(self) -> list:
        return list((self.repo / ".claude" / "claude-bestpractice" / "checkpoints").iterdir())

    def test_a_session_that_did_work_still_gets_its_compaction(self):
        self.start()
        self.write("pipeline.py", "run = True\n")
        proc = self.compact()
        self.assertEqual(0, proc.returncode,
                         f"the founder's /compact was cancelled: {proc.stderr[:300]}")

    def test_it_stays_allowed_however_often_it_is_asked(self):
        """The old gate refused the FIRST manual compaction of a session and let the second
        through, which is what made it read as a glitch rather than as a rule."""
        self.start()
        self.write("pipeline.py", "run = True\n")
        self.assertEqual([0, 0, 0], [self.compact().returncode for _ in range(3)])

    def test_custom_instructions_do_not_change_the_answer(self):
        """What the founder loses when the command is cancelled: `/compact <instructions>`
        carries them in the event, and a refusal throws them away with the command."""
        self.start()
        self.write("pipeline.py", "run = True\n")
        proc = self.compact(custom_instructions="carry on with the design work")
        self.assertEqual(0, proc.returncode, proc.stderr)

    def test_an_automatic_compaction_is_allowed_too(self):
        """`auto` means the harness is compacting because the window is FULL. The session
        is already at the wall and has no turn to spend on anything."""
        self.start()
        self.write("pipeline.py", "run = True\n")
        self.assertEqual(0, self.compact(trigger="auto").returncode)

    def test_the_checkpoint_is_written_on_either_trigger(self):
        """Not blocking is not the same as doing nothing: the snapshot is the half that
        survives the window, and writing it is this hook's whole job."""
        for trigger in ("manual", "auto"):
            with self.subTest(trigger=trigger):
                self.setUp()
                self.start()
                self.write("pipeline.py", "run = True\n")
                self.compact(trigger=trigger)
                self.assertTrue(self.checkpoints())

    def test_a_session_that_changed_nothing_compacts_too(self):
        self.start()
        self.assertEqual(0, self.compact().returncode)


class TestTheNotesAreAskedForOnceAtStop(GateCase):
    """The substance that never left the conversation — the finding reasoned out and never
    filed, the approach abandoned and never recorded. Nothing on disk carries it, and after
    a compaction the model is nearly new.

    Asked here because this is the only event whose word reaches the model: a Stop hook's
    feedback continues the conversation and the model acts on it, which was verified
    against the CLI before this was written. Asked as FEEDBACK and not as a refusal,
    because a refusal is counted by the escalation above and four of them end the turn
    UNVERIFIED — a false failure on work that passed its suite is a worse outcome than a
    note nobody wrote."""

    def a_long_verified_turn(self, calls: int = 99, session: str = "s1"):
        """A session past the threshold, with a card, a WITNESSED green suite, and a clean
        finish.

        The suite has to be witnessed rather than read: an artifact on its own is an
        UNVERIFIED finish, which is a recorded failure and never reaches the ask. Pinned
        to the standard library so the fixture needs no third-party runner, and kept under
        `tests/`, which the gate exempts — so the material change stays `feature.py` alone
        and the drift check has nothing to say about the fixture's own scaffolding.

        Named `test_smoke.py` because the gate does not only run what `test_command`
        says: it drives the runner itself to count what ran, and on a machine that has
        pytest that runner is pytest, which collects `test_*.py` and nothing else. Under
        the name this fixture first used, the count came back "0 run" and the gate
        correctly refused a suite that had proved nothing — here, in CI, and nowhere on a
        machine without pytest installed. A fixture whose verdict depends on what is
        installed proves nothing either.
        """
        from claude_bestpractice import sessions

        self.configure(test_command=[
            sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py",
        ])
        self.write(
            "tests/test_smoke.py",
            "import unittest\n\n\nclass Smoke(unittest.TestCase):\n"
            "    def test_it_runs(self):\n        self.assertTrue(True)\n",
        )
        self.start(session)
        task = self.claim_a_task(session, "feature.py")
        self.write("feature.py", "x = 1\n")
        time.sleep(0.02)
        self.write("junit.xml", JUNIT_PASS)
        sessions.touch(self.ctx(), sid(self.repo, session), tool_calls=calls)
        return task

    def asked(self, proc) -> str:
        """The demand this Stop carried, or "" when it carried none."""
        try:
            payload = json.loads(proc.stdout or "{}")
        except json.JSONDecodeError:
            return ""
        return payload.get("hookSpecificOutput", {}).get("additionalContext", "")

    def test_a_long_session_that_filed_nothing_is_asked(self):
        task = self.a_long_verified_turn()
        said = self.asked(self.stop())
        self.assertIn("LEARNED", said)
        self.assertIn("RULED OUT", said)
        self.assertIn(task.id, said, "the ask named no card, so it named no writable target")

    def test_the_ask_is_feedback_and_never_a_failed_record(self):
        """The whole reason it is not a `block`. A blocked Stop is counted, and the fourth
        one files a permanent failed attempt and an UNVERIFIED finish against work that
        passed — which would make asking for notes more expensive than never asking."""
        from claude_bestpractice import sessions, store

        self.a_long_verified_turn()
        proc = self.stop()
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertFalse(store.tier_b(self.ctx(), "unverified.jsonl").exists())
        record = sessions.get(self.ctx(), sid(self.repo, "s1"))
        self.assertFalse(record.tool_signatures.get("_consecutive_blocks"))

    def test_it_is_asked_once_and_never_again(self):
        """One unignorable interruption is the entire budget, and the mark is written
        before the ask — so a session that ignores it or dies does not meet it twice."""
        self.a_long_verified_turn()
        self.assertTrue(self.asked(self.stop()))
        self.assertEqual("", self.asked(self.stop()))

    def test_it_never_names_a_card_that_belongs_to_a_sibling(self):
        """`checkpoint._carried` may over-report into this session's own restore and it
        costs nothing. An ask is different: it hands out a WRITE command, and the first
        card in `doing` may belong to a live sibling that is still working on it."""
        theirs = plan.add(self.ctx(), "a sibling's work", body="theirs",
                          paths=["their.py"], done_when="stated")
        plan.claim(self.ctx(), theirs.id, "some-other-session", "feat/theirs")

        ours = self.a_long_verified_turn()
        said = self.asked(self.stop())
        self.assertIn(ours.id, said)
        self.assertNotIn(theirs.id, said, "it named a card this session does not hold")

    def test_the_ask_settles_the_turn_like_any_verified_finish(self):
        """The ask ends the hook, so what `_allow` does was skipped: a turn refused twice and
        then fixed kept both blocks on the counter, and its lease stayed held against every
        sibling."""
        from claude_bestpractice import sessions

        self.a_long_verified_turn()
        me = sid(self.repo, "s1")
        self.assertIsNone(sessions.acquire_lease(self.ctx(), me, "feature.py"))
        payload = {**sessions.get(self.ctx(), me).tool_signatures, "_consecutive_blocks": 2}
        sessions.touch(self.ctx(), me, tool_signatures=payload)

        self.assertTrue(self.asked(self.stop()), "precondition: this Stop asks for the notes")
        self.assertFalse(sessions.get(self.ctx(), me).tool_signatures.get("_consecutive_blocks"))
        self.assertEqual([], sessions.leases_held_by(self.ctx(), me))

    def test_the_mark_survives_the_session_s_next_tool_call(self):
        """`pre-tool` rewrites `tool_signatures` on every allowed call and keeps the signature
        counts and the Stop gate's own `_` keys, nothing else. A mark under any other name is
        dropped by the next Write, and a once-per-session ask whose mark evaporates is an ask
        on every turn."""
        self.a_long_verified_turn()
        self.assertTrue(self.asked(self.stop()))
        self.gate("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Edit",
            "tool_input": {"file_path": str(self.repo / "feature.py"), "new_string": "x = 2"},
        })
        self.assertEqual("", self.asked(self.stop()))

    def test_a_session_that_wrote_its_dead_ends_down_is_left_alone(self):
        from claude_bestpractice import attempts

        self.a_long_verified_turn()
        attempts.record(self.ctx(), title="the fast path", why="it deadlocked on the lease",
                        paths=["feature.py"], outcome=attempts.FAILED,
                        session_id=sid(self.repo, "s1"))
        self.assertEqual("", self.asked(self.stop()))

    def test_a_session_whose_card_carries_a_body_is_left_alone(self):
        task = self.a_long_verified_turn()
        plan.amend(self.ctx(), task.id, note="what this window learned, already written")
        self.assertEqual("", self.asked(self.stop()))

    def test_a_short_session_is_not_asked(self):
        """Eight calls in there is nothing to hand forward, and being asked anyway is what
        teaches an agent that this plugin is noise."""
        self.a_long_verified_turn(calls=8)
        self.assertEqual("", self.asked(self.stop()))

    def test_zero_switches_it_off(self):
        self.configure(notes_after_calls=0)
        self.a_long_verified_turn()
        self.assertEqual("", self.asked(self.stop()))

    def test_a_refused_turn_is_not_asked(self):
        """A turn being refused has something more urgent to say, and the ask would be
        speaking over the evidence demand that is the point of the gate."""
        self.start()
        self.claim_a_task("s1", "feature.py")
        self.write("feature.py", "x = 1\n")
        from claude_bestpractice import sessions

        sessions.touch(self.ctx(), sid(self.repo, "s1"), tool_calls=99)
        proc = self.stop()
        self.assertEqual(2, proc.returncode, "precondition: no evidence, so a refusal")
        self.assertEqual("", self.asked(proc))

    def test_it_fits_the_per_turn_budget(self):
        """Per-turn injection is paid for again on every later turn of the session."""
        from claude_bestpractice import hookio

        self.a_long_verified_turn()
        self.assertLessEqual(len(self.asked(self.stop())), hookio.MAX_PER_TURN_CHARS)

    def test_every_command_it_names_is_one_that_exists(self):
        """The version of this demand that lived in the compaction hook spent the session's
        one interruption on `claude-bp-attempt record` — not a subcommand, the verb is
        `add` — on `claim` to write a body it cannot write, and on `claude-bp-decide`,
        which gives a model no way to file anything at all.

        Asserted by invoking each command rather than by matching its text, because a
        string assertion is what let the wrong spelling live: the test that guarded this
        pinned the broken one in place.
        """
        import re
        import subprocess

        self.a_long_verified_turn()
        said = self.asked(self.stop())

        named = set(re.findall(r"claude-bp-[a-z]+(?:\s+[a-z]+)?", said))
        self.assertTrue(named, "the demand named no command at all")
        for phrase in sorted(named):
            cli, _, sub = phrase.partition(" ")
            with self.subTest(command=phrase):
                self.assertTrue((BIN / cli).exists(), f"{cli} is not a gate that ships")
                argv = [sys.executable, str(BIN / cli)] + ([sub] if sub else []) + ["--help"]
                proc = subprocess.run(argv, capture_output=True, text=True, timeout=60,
                                      cwd=str(self.repo))
                self.assertEqual(0, proc.returncode,
                                 f"`{phrase}` is named in the demand and does not exist:\n"
                                 f"{proc.stderr}")


class TestAutoModeDenialsAreVisible(GateCase):
    """This plugin decides one half of the permission question and the classifier decides
    the other. Until `PermissionDenied` existed nothing here could see the other half, so
    every "it asked me again" arrived as a screenshot."""

    def denied(self, tool: str, tool_input: dict):
        return self.gate("permission-denied", {
            "session_id": "s1", "hook_event_name": "PermissionDenied",
            "tool_name": tool, "tool_input": tool_input, "cwd": str(self.repo),
        })

    def test_a_denial_is_recorded_and_reported(self):
        self.start()
        self.assertEqual(0, self.denied("EnterWorktree", {"path": "/somewhere/else"}).returncode)
        proc = self.gate("session-start", {"session_id": "s2", "cwd": str(self.repo),
                                           "hook_event_name": "SessionStart", "source": "startup"})
        said = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("AUTO MODE REFUSED", said)
        self.assertIn("EnterWorktree", said)

    def test_it_never_blocks_because_the_denial_already_happened(self):
        self.start()
        self.assertEqual(0, self.denied("Bash", {"command": "ssh prod"}).returncode)

    def test_a_credential_in_the_denied_command_is_scrubbed(self):
        self.start()
        self.denied("Bash", {"command": 'DB_PASSWORD="hunter2hunter2" ./deploy.sh'})
        proc = self.gate("session-start", {"session_id": "s2", "cwd": str(self.repo),
                                           "hook_event_name": "SessionStart", "source": "startup"})
        said = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertNotIn("hunter2hunter2", said)

    def test_nothing_denied_says_nothing(self):
        self.start()
        proc = self.gate("session-start", {"session_id": "s2", "cwd": str(self.repo),
                                           "hook_event_name": "SessionStart", "source": "startup"})
        self.assertNotIn("AUTO MODE REFUSED",
                         json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"])


class TestPreTool(GateCase):
    def decision(self, proc: subprocess.CompletedProcess) -> str | None:
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]
        except (json.JSONDecodeError, KeyError, TypeError):
            return None

    def assertNotRefused(self, proc, message: str = "") -> None:
        """The gate did not refuse this — silently, or by vouching for it.

        Three answers, not two. `assertIsNone` was the right test while the only
        alternative to a refusal was silence; since the plugin also vouches for work it
        ordered or already governs (#99, #102), reading silence as the only shape of
        "not refused" makes an approval indistinguishable from a denial.
        """
        self.assertNotEqual("deny", self.decision(proc), message or (proc.stdout + proc.stderr))


    def test_allows_ordinary_work(self):
        self.start()
        proc = self.gate(
            "pre-tool",
            {
                "session_id": "s1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "tool_input": {"file_path": str(self.repo / "a.py"), "content": "x = 1\n"},
            },
        )
        self.assertEqual(proc.returncode, 0)
        self.assertNotRefused(proc)

    def test_denies_a_credential_write(self):
        self.start()
        proc = self.gate(
            "pre-tool",
            {
                "session_id": "s1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "tool_input": {
                    "file_path": str(self.repo / "cfg.py"),
                    "content": 'KEY = "AKIAIOSFODNN7EXAMPLE"\n',
                },
            },
        )
        self.assertEqual(self.decision(proc), "deny")
        self.assertFalse((self.repo / "cfg.py").exists())

    def test_allows_an_env_var_reference(self):
        """The fix the gate recommends must not itself be blocked."""
        self.start()
        proc = self.gate(
            "pre-tool",
            {
                "session_id": "s1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "tool_input": {
                    "file_path": str(self.repo / "cfg.py"),
                    "content": 'API_KEY = os.environ["API_KEY"]\n',
                },
            },
        )
        self.assertNotRefused(proc)

    def bash_event(self, command: str, session_id: str = "s1") -> dict:
        return {
            "session_id": session_id,
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": command},
        }

    def test_denies_a_repeated_signature(self):
        """The identical command back to back with nothing in between is a stuck loop."""
        self.start()
        event = self.bash_event("npm test")
        decisions = [self.decision(self.gate("pre-tool", event)) for _ in range(6)]
        self.assertIn("deny", decisions)

    def test_the_ordinary_fix_loop_is_never_denied(self):
        """Run the suite, fix a thing, run it again. That is the work, not a loop.

        The counter used to be a session lifetime total, so the fourth `npm test` of a
        session was refused for the rest of it — and `npm test` is the command the Stop
        gate orders the agent to run. The two gates deadlocked: finish refused for want
        of a test run, test run refused for having been run before, nothing clearing
        either. This is the single most common shape of an agent's turn.
        """
        self.start()
        for round_number in range(1, 6):
            suite = self.decision(self.gate("pre-tool", self.bash_event("npm test")))
            self.assertNotEqual("deny", suite, f"the suite was refused on round {round_number}")
            self.gate("pre-tool", self.bash_event(f"grep -n thing_{round_number} src.py"))

    def test_doing_anything_else_clears_the_streak(self):
        """A count with no way down is a ratchet, and this one is not meant to be."""
        self.start()
        event = self.bash_event("npm test")
        decisions = [self.decision(self.gate("pre-tool", event)) for _ in range(6)]
        self.assertIn("deny", decisions, "precondition: the streak must trip first")

        self.gate("pre-tool", self.bash_event("git status"))
        self.assertNotEqual(
            "deny",
            self.decision(self.gate("pre-tool", event)),
            "still refused after doing something else — the count never comes down",
        )

    def test_a_registry_written_beside_the_ledger_is_refused_at_write_time(self):
        """End to end: the check that only ran at SessionStart now fires on the write.

        The duplicate in the report was wired into three entry points and committed twice
        before anyone saw it, because nothing spoke while it was still one file (#103).
        """
        from claude_bestpractice import plan

        self.start()
        plan.add(self.ctx(), "a task the ledger already holds", done_when="stated", paths=["src/app.py"])
        proc = self.gate("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {
                "file_path": str(self.repo / "docs/TODO.md"),
                "content": "# TODO\n\n- [ ] recheck the limit\n- [ ] backfill the skus\n",
            },
        })
        self.assertEqual("deny", self.decision(proc), proc.stdout + proc.stderr)

    def test_fails_closed_on_garbage(self):
        proc = subprocess.run(
            [sys.executable, str(BIN / "pre-tool")],
            input="not json",
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 2)

    def edit_event(self, session_id: str, relpath: str) -> dict:
        return {
            "session_id": session_id,
            "hook_event_name": "PreToolUse",
            "tool_name": "Edit",
            "tool_input": {"file_path": str(self.repo / relpath), "new_string": "y = 2"},
        }

    def test_denies_a_file_another_live_session_is_editing(self):
        """In ONE worktree, where the second write really does land on the first one's
        file. A silent overwrite is worse than a merge conflict: neither side finds out."""
        self.start("alpha")
        self.start("beta")
        self.gate("pre-tool", self.edit_event("alpha", "src/shared.py"))

        proc = self.gate("pre-tool", self.edit_event("beta", "src/shared.py"))
        self.assertEqual(self.decision(proc), "deny")
        reason = json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("alpha"[:8], reason)

    def test_a_session_may_keep_editing_its_own_file(self):
        self.start("alpha")
        for _ in range(2):
            proc = self.gate("pre-tool", self.edit_event("alpha", "src/mine.py"))
        self.assertNotRefused(proc)

    def test_different_files_do_not_contend(self):
        self.start("alpha")
        self.start("beta")
        self.gate("pre-tool", self.edit_event("alpha", "src/a.py"))
        proc = self.gate("pre-tool", self.edit_event("beta", "src/b.py"))
        self.assertNotRefused(proc)

    def test_lease_is_released_when_the_turn_ends_cleanly(self):
        self.start("alpha")
        self.start("beta")
        self.gate("pre-tool", self.edit_event("alpha", "src/shared.py"))

        from claude_bestpractice import sessions

        self.assertEqual(sessions.leases_held_by(self.ctx(), sid(self.repo, "alpha")), ["src/shared.py"])
        self.stop("alpha")  # nothing changed, so the gate allows and releases
        self.assertEqual(sessions.leases_held_by(self.ctx(), sid(self.repo, "alpha")), [])
        self.assertNotRefused(self.gate("pre-tool", self.edit_event("beta", "src/shared.py")))

    def test_a_sibling_in_its_own_tree_is_told_rather_than_refused(self):
        """Two trees are two files. The second writer produces a merge, and git resolves
        merges — refusing there guarded a risk the worktree rule had already removed, and
        it cost a real session twenty minutes on a path whose holder had committed and
        moved on (#163). The overlap is still worth knowing, so both sides are told."""
        from claude_bestpractice import inbox

        tree = self.add_worktree("sibling")
        self.start("alpha")
        self.gate("pre-tool", self.edit_event("alpha", "src/shared.py"))

        theirs = dict(self.edit_event("beta", "src/shared.py"), cwd=str(tree))
        theirs["tool_input"] = {"file_path": str(tree / "src/shared.py"), "new_string": "y = 2"}
        self.gate("session-start", {"session_id": "beta", "hook_event_name": "SessionStart",
                                    "source": "startup", "cwd": str(tree)})
        self.assertNotRefused(self.gate("pre-tool", theirs))

        ctx = self.ctx()
        held = inbox.pending(ctx, sid(self.repo, "alpha"))
        got = inbox.pending(ctx, sid(tree, "beta"))
        self.assertTrue([n for n in held if "src/shared.py" in n.get("text", "")],
                        "the holder was never told a sibling was in the same file")
        self.assertTrue([n for n in got if "src/shared.py" in n.get("text", "")],
                        "the second session was never told either")

    def test_a_commit_ends_this_sessions_claims(self):
        """A committed file is not being edited, and holding it is a false statement about
        the world that costs a sibling the rest of the TTL."""
        from claude_bestpractice import sessions

        self.start("alpha")
        self.start("beta")
        self.gate("pre-tool", self.edit_event("alpha", "src/shared.py"))
        self.assertEqual(["src/shared.py"],
                         sessions.leases_held_by(self.ctx(), sid(self.repo, "alpha")))

        self.gate("pre-tool", {
            "session_id": "alpha", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": 'git commit -m "fix(auth): stop dropping the refresh token"'},
        })

        self.assertEqual([], sessions.leases_held_by(self.ctx(), sid(self.repo, "alpha")))
        self.assertNotRefused(self.gate("pre-tool", self.edit_event("beta", "src/shared.py")))

    def test_dead_session_lease_does_not_block_forever(self):
        """One crashed session must not poison a path permanently."""
        from claude_bestpractice import sessions

        ctx = self.ctx()
        sessions.register(
            ctx,
            sessions.SessionRecord(
                session_id="ghost",
                pid=999_999_999,
                # The pid is only evidence when it is the CLI's own; see helpers.record.
                pid_trust=sessions.PID_TRUST_OWNER,
                worktree=ctx.worktree_root.as_posix(),
                branch=ctx.branch,
                baseline_commit=ctx.head,
                started_at=time.time(),
                heartbeat_at=time.time(),
            ),
        )
        sessions.acquire_lease(ctx, "ghost", "src/shared.py")

        self.start("live")
        self.assertNotRefused(self.gate("pre-tool", self.edit_event("live", "src/shared.py")))

    def test_tracks_touched_files(self):
        self.start()
        self.gate(
            "pre-tool",
            {
                "session_id": "s1",
                "hook_event_name": "PreToolUse",
                "tool_name": "Edit",
                "tool_input": {"file_path": str(self.repo / "src" / "x.py"), "new_string": "y = 2"},
            },
        )
        from claude_bestpractice import sessions

        self.assertIn("src/x.py", sessions.get(self.ctx(), sid(self.repo, "s1")).last_touched)


class TestEvidenceGate(GateCase):
    def test_allows_when_nothing_changed(self):
        self.start()
        self.assertEqual(self.stop().returncode, 0)

    def test_blocks_a_change_with_no_evidence(self):
        self.start()
        self.write("feature.py", "x = 1\n")
        proc = self.stop()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not done yet", proc.stderr)
        self.assertIn("was not read", proc.stderr)

    def test_accepts_fresh_passing_evidence(self):
        self.start()
        self.claim_a_task("s1", "feature.py")
        self.write("feature.py", "x = 1\n")
        time.sleep(0.02)
        self.write("junit.xml", JUNIT_PASS)
        proc = self.stop()
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_a_continuation_still_verifies(self):
        """stop_hook_active bounds the loop, not the check.

        It used to allow unconditionally, which made the gate fire exactly ONCE per user
        turn: block, then every later Stop in that turn passed with no verification, no
        durable record, and leases still held against siblings. The escalation ceiling of
        four was unreachable past one — proven in a live session.
        """
        self.start()
        self.write("app.py", "x = 2\n")
        codes = [self.stop().returncode]
        codes += [self.stop(stop_hook_active=True).returncode for _ in range(4)]
        self.assertEqual(codes[:4], [2, 2, 2, 2], "a continuation skipped verification")
        self.assertEqual(codes[4], 0, "the escalation ceiling never released the turn")

    def test_blocks_scope_drift(self):
        self.start()
        self.write("src/auth.py", "x = 1\n")
        self.commit()
        self.gate(
            "prompt-capture",
            {
                "session_id": "s1",
                "hook_event_name": "UserPromptSubmit",
                "prompt": "update src/auth.py only",
            },
        )
        self.write("src/auth.py", "x = 2\n")
        self.write("src/billing.py", "y = 9\n")
        time.sleep(0.02)
        self.write("junit.xml", JUNIT_PASS)
        proc = self.stop()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Scope drift", proc.stderr)
        self.assertIn("src/billing.py", proc.stderr)

    def test_drift_sees_a_new_directory_and_a_name_git_quotes(self):
        """`git status` said `?? payments/` and `"src/caf\\303\\251.py"`, and neither names
        the file that changed — so both read as already committed and were forgiven."""
        self.write("src/auth.py", "x = 1\n")
        self.write("src/café.py", "x = 1\n")
        self.commit()
        self.start()
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": "update src/auth.py only"})
        self.write("src/auth.py", "x = 2\n")
        self.write("payments/stripe.py", "KEY = 'x'\n")
        self.write("src/café.py", "x = 2\n")
        proc = self.stop()
        self.assertEqual(proc.returncode, 2)
        drift = next((part for part in proc.stderr.split("\n\n") if "Scope drift" in part), "")
        self.assertIn("payments/stripe.py", drift)
        self.assertIn("src/café.py", drift)

    def test_gives_up_after_the_escalation_ceiling(self):
        """A gate that wedges the workflow forever gets uninstalled, and then enforces nothing."""
        self.start()
        self.write("feature.py", "x = 1\n")

        from claude_bestpractice import evidence

        codes = [self.stop().returncode for _ in range(evidence.MAX_CONSECUTIVE_BLOCKS + 1)]
        self.assertEqual(codes[: evidence.MAX_CONSECUTIVE_BLOCKS], [2] * evidence.MAX_CONSECUTIVE_BLOCKS)
        self.assertEqual(codes[-1], 0)

        from claude_bestpractice import store

        markers = store.read_jsonl(store.tier_b(self.ctx(), "unverified.jsonl"))
        self.assertEqual(len(markers), 1)
        self.assertEqual(markers[0]["session_id"], sid(self.repo, "s1"))

    def test_unverified_finish_surfaces_on_the_next_board(self):
        self.start()
        self.write("feature.py", "x = 1\n")
        from claude_bestpractice import evidence

        for _ in range(evidence.MAX_CONSECUTIVE_BLOCKS + 1):
            self.stop()
        body = json.loads(self.start("next").stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("UNVERIFIED", body)

    def test_unlisted_work_is_refused_at_the_finish(self):
        """The ledger was advisory in a product whose premise is that the board tells the
        truth about what the other sessions are doing. A session could rewrite the
        importer for three hours and appear, to every sibling, to be doing nothing.
        """
        self.start()
        self.write("feature.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)

        proc = self.stop()
        self.assertEqual(2, proc.returncode)
        self.assertIn("Nothing on the board", proc.stderr)
        self.assertIn("claude-bp-plan add", proc.stderr, "a refusal must name the way through")

    def test_finished_work_already_in_the_trunk_is_not_demanded(self):
        """The demand counted files against `baseline_commit` — where the session STARTED
        — so a session whose work was merged, deployed and pushed was told "46 file(s)
        changed and no task in the ledger is claimed by it" over a tree identical to the
        trunk. Claiming something then is worse than not: it puts work on the board that
        is not happening (#149)."""
        self.start()
        self.write("feature.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)
        self.commit("the work, finished and on the trunk")

        proc = self.stop()
        self.assertNotIn("Nothing on the board", proc.stderr)

    def test_a_branch_squash_merged_on_the_remote_is_not_demanded(self):
        """A squash rewrites the commits, so the branch is an ancestor of nothing, and the merge
        happens on GitHub, so the clone's own `main` has not moved. Asked of both, finished work
        was "commits the trunk does not have": measured live, a session that claimed, merged on
        the founder's `+merge` and closed its card was refused for having no card, and filed
        UNVERIFIED over work already on the trunk. Settled by the repository's one definition
        of landed work, against the remote trunk, by ancestry or by content."""
        from helpers import add_origin, another_clone

        self.start()
        self.write("base.py", "x = 0\n")
        self.commit("shared history")
        origin = add_origin(self.repo, self.tmp)
        git(["switch", "-qc", "feat/squashed"], self.repo)
        self.write("feature.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)
        self.commit("work only this branch has")
        git(["push", "-q", "origin", "feat/squashed"], self.repo)
        other = another_clone(origin, self.tmp / "github")
        git(["merge", "--squash", "-q", "origin/feat/squashed"], other)
        git(["commit", "-qm", "the work (#1)"], other)
        git(["push", "-q", "origin", "HEAD:main"], other)
        git(["fetch", "-q", "origin"], self.repo)

        self.assertNotIn("Nothing on the board", self.stop().stderr)

    def test_uncommitted_work_is_still_demanded(self):
        """The narrowing must not let a session edit files invisibly — which is the whole
        reason the demand exists."""
        self.start()
        self.write("feature.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)
        self.commit("committed")
        self.write("feature.py", "x = 2  # not committed\n")

        self.assertIn("Nothing on the board", self.stop().stderr)

    def test_commits_the_trunk_does_not_have_are_still_demanded(self):
        """A branch mid-flight is exactly what a sibling needs warning about."""
        self.start()
        self.write("base.py", "x = 0\n")
        self.commit("shared history")
        git(["switch", "-qc", "feat/in-flight"], self.repo)
        self.write("feature.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)
        self.commit("work only this branch has")

        self.assertIn("Nothing on the board", self.stop().stderr)

    def test_a_repository_with_no_discoverable_trunk_is_still_demanded(self):
        """Fails loud, not quiet. There is no origin/HEAD and no branch by a trunk name,
        so the base cannot be determined — and a gate that stands down whenever it is
        unsure stands down in every unusual repository."""
        self.start()
        self.write("feature.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)
        self.commit("committed, and nothing to compare it against")
        git(["branch", "-m", "wip/no-trunk-here"], self.repo)

        from claude_bestpractice import gitpolicy

        self.assertEqual("", gitpolicy.default_branch(self.ctx()),
                         "precondition: the trunk has to be genuinely undiscoverable")
        self.assertIn("Nothing on the board", self.stop().stderr)

    def test_an_unanswered_question_holds_the_turn(self):
        """The same shape as an open pull request and an unlisted change: something a
        sibling is waiting on that the session can otherwise walk straight past."""
        from claude_bestpractice import inbox

        self.start()
        self.claim_a_task("s1", "feature.py")
        self.write("feature.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)
        inbox.ask(self.ctx(), sid(self.repo, "s1"),
                  "are you still in schemas.py?", sender="them")

        proc = self.stop()
        self.assertEqual(2, proc.returncode)
        self.assertIn("unanswered", proc.stderr)
        self.assertIn("claude-bp answer", proc.stderr, "a refusal must name the way through")

    def test_answering_it_lets_the_turn_end(self):
        from claude_bestpractice import inbox

        self.start()
        self.claim_a_task("s1", "feature.py")
        self.write("feature.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)
        me = sid(self.repo, "s1")
        got = inbox.ask(self.ctx(), me, "are you still in schemas.py?", sender="them")
        inbox.answer(self.ctx(), me, got, "committed, take it")

        self.assertNotIn("unanswered", self.stop().stderr)

    def test_being_blocked_on_a_file_asks_the_holder_and_holds_their_turn(self):
        """The whole path, end to end, and the reason this exists.

        Telling the holder left them free to say nothing and keep the file: the blocked
        session waited out the full thirty-minute TTL while the holder had committed
        twenty minutes earlier and moved on. Now the holder cannot end a turn on it.
        """
        self.start("holder")
        self.claim_a_task("holder", "schemas.py")
        self.write("schemas.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)
        # The holder takes the lease by writing, exactly as a session does.
        self.gate("pre-tool", {
            "session_id": "holder", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "schemas.py"), "content": "x = 1\n"},
        })
        # A sibling is refused on it, which is what puts the question.
        blocked = self.gate("pre-tool", {
            "session_id": "other", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.repo / "schemas.py"), "content": "x = 2\n"},
        })
        self.assertIn("editing", json.loads(blocked.stdout)["hookSpecificOutput"]
                      ["permissionDecisionReason"], "precondition: the sibling must be refused")

        held = self.stop("holder")
        self.assertEqual(2, held.returncode)
        self.assertIn("unanswered", held.stderr)
        self.assertIn("schemas.py", held.stderr)

    def test_a_plain_fact_does_not_hold_the_turn(self):
        """Most of what this channel carries needs no reply, and a channel that stops a
        turn for every one of them is a channel the founder switches off."""
        from claude_bestpractice import inbox

        self.start()
        self.claim_a_task("s1", "feature.py")
        self.write("feature.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)
        inbox.post(self.ctx(), sid(self.repo, "s1"), "the suite is RED", sender="them")

        self.assertNotIn("unanswered", self.stop().stderr)

    def test_the_command_the_refusal_names_actually_satisfies_it(self):
        """`claim` stamped `cli-<branch>` as the owner, so the task belonged to somebody
        the registry had never heard of and the demand could not be cleared by its own
        instruction. Identity is (harness id, worktree) in the CLI too."""
        self.start()
        self.write("feature.py", "x = 1\n")
        task = plan.add(self.ctx(), "what this turn is doing", paths=["feature.py"], done_when="stated")
        claimed = subprocess.run(
            [sys.executable, str(BIN / "claude-bp-plan"), "claim", task.id],
            capture_output=True, text=True, cwd=str(self.repo), timeout=60,
            env={**os.environ, "CLAUDE_CODE_SESSION_ID": "s1"},
        )
        self.assertEqual(0, claimed.returncode, claimed.stderr)

        self.write("junit.xml", JUNIT_PASS)
        proc = self.stop()
        self.assertEqual(0, proc.returncode, proc.stderr)

    def test_counter_resets_after_a_success(self):
        self.start()
        self.claim_a_task("s1", "feature.py")
        self.write("feature.py", "x = 1\n")
        self.assertEqual(self.stop().returncode, 2)
        time.sleep(0.02)
        self.write("junit.xml", JUNIT_PASS)
        self.assertEqual(self.stop().returncode, 0)

        from claude_bestpractice import sessions

        rec = sessions.get(self.ctx(), sid(self.repo, "s1"))
        self.assertEqual(rec.tool_signatures.get("_consecutive_blocks"), 0)


class TestATreeLetGoStaysLetGo(GateCase):
    """Issue #255. The ceiling let a tree go after four blocks, and the next message began
    four more over the same tree — each a full run of the suite, 5,887 tests at a time, with
    nothing in the tree changed since."""

    def setUp(self) -> None:
        super().setUp()
        self.a_red_suite()
        self.start()
        self.write("feature.py", "x = 1\n")

    def let_go(self) -> None:
        from claude_bestpractice import evidence

        codes = [self.stop().returncode for _ in range(evidence.MAX_CONSECUTIVE_BLOCKS + 1)]
        self.assertEqual(0, codes[-1], "precondition: the ceiling let the tree go")

    def test_the_next_message_over_the_same_tree_ends_without_a_block(self):
        self.let_go()
        proc = self.stop()
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("nothing in this tree has changed", proc.stderr)

    def test_let_go_inside_one_turn_is_remembered_too(self):
        """The ceiling as it fires in the live loop: one message, every Stop after the first
        flagged `stop_hook_active`."""
        from claude_bestpractice import evidence

        for attempt in range(evidence.MAX_CONSECUTIVE_BLOCKS + 1):
            last = self.stop(stop_hook_active=attempt > 0)
        self.assertEqual(0, last.returncode, "precondition: the ceiling let the tree go")
        self.assertEqual(0, self.stop().returncode)

    def test_the_suite_is_not_run_again(self):
        self.let_go()
        before = self.ran()
        self.assertGreater(before, 0, "precondition: the suite ran while it was refused")
        self.stop()
        self.assertEqual(before, self.ran())

    def test_it_is_not_filed_twice(self):
        from claude_bestpractice import store

        self.let_go()
        self.stop()
        self.assertEqual(1, len(store.read_jsonl(store.tier_b(self.ctx(), "unverified.jsonl"))))

    def test_a_changed_tree_is_judged_from_the_start(self):
        from claude_bestpractice import evidence

        self.let_go()
        self.write("feature.py", "x = 2\n")
        proc = self.stop()
        self.assertEqual(2, proc.returncode)
        self.assertIn(f"[1/{evidence.MAX_CONSECUTIVE_BLOCKS}]", proc.stderr)

    def test_something_new_to_refuse_is_still_refused(self):
        from claude_bestpractice import inbox

        self.let_go()
        inbox.ask(self.ctx(), sid(self.repo, "s1"), "are you still in schemas.py?", sender="them")
        proc = self.stop()
        self.assertEqual(2, proc.returncode)
        self.assertIn("unanswered", proc.stderr)

    def test_a_different_test_command_is_judged_again(self):
        self.let_go()
        self.configure(test_command=[sys.executable, "-c", "raise SystemExit(1)"])
        self.assertEqual(2, self.stop().returncode)

    def test_a_finish_the_suite_could_not_witness_is_remembered_too(self):
        """Let go without the ceiling: a suite that exits 0 without saying what it ran is
        UNVERIFIED at the first Stop, and the next one over the same tree runs nothing."""
        self.configure(test_command=[
            sys.executable, "-c", f"open({str(self.runs)!r}, 'a').write('x')",
        ])
        self.claim_a_task("s1", "feature.py")
        first = self.stop()
        self.assertEqual(0, first.returncode, first.stderr)
        self.assertIn("finishing UNVERIFIED", first.stderr)
        before = self.ran()

        again = self.stop()
        self.assertEqual(0, again.returncode, again.stderr)
        self.assertIn("nothing in this tree has changed", again.stderr)
        self.assertEqual(before, self.ran())

    def test_an_hour_later_it_is_judged_again(self):
        """Decision 0013's bound: a failure outside the tree must be able to clear."""
        from claude_bestpractice import sessions

        self.let_go()
        record = sessions.get(self.ctx(), sid(self.repo, "s1"))
        signatures = dict(record.tool_signatures)
        signatures["_let_go_at"] = signatures["_let_go_at"] - 3601
        sessions.touch(self.ctx(), record.session_id, tool_signatures=signatures)
        self.assertEqual(2, self.stop().returncode)


class TestCheckpoint(GateCase):
    def test_writes_a_checkpoint_with_provenance(self):
        self.start()
        proc = self.gate(
            "checkpoint",
            {"session_id": "s1", "hook_event_name": "PreCompact", "trigger": "auto"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        files = list((self.repo / ".claude" / "claude-bestpractice" / "checkpoints").glob("*.md"))
        self.assertEqual(len(files), 1)
        text = files[0].read_text()
        self.assertIn("baseline_commit:", text)
        self.assertIn("capture: extractive", text)
        self.assertIn("git_sha:", text)

    def test_scrubs_secrets_from_the_transcript(self):
        self.start()
        transcript = self.tmp / "t.jsonl"
        # In the shape the harness writes a founder's turn: the checkpoint reads what a person
        # typed, which an entry with no moment and no sender is not.
        from helpers import turn

        transcript.write_text(json.dumps(turn("deploy with AKIAIOSFODNN7EXAMPLE please",
                                              time.time())) + "\n")
        self.gate(
            "checkpoint",
            {
                "session_id": "s1",
                "hook_event_name": "PreCompact",
                "trigger": "auto",
                "transcript_path": str(transcript),
            },
        )
        text = next((self.repo / ".claude" / "claude-bestpractice" / "checkpoints").glob("*.md")).read_text()
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", text)
        self.assertIn("[REDACTED]", text)

    def test_survives_an_unreadable_transcript(self):
        """The format is internal and changes between releases. Degrade, never fail."""
        self.start()
        proc = self.gate(
            "checkpoint",
            {
                "session_id": "s1",
                "hook_event_name": "PreCompact",
                "trigger": "auto",
                "transcript_path": "/nonexistent/path.jsonl",
            },
        )
        self.assertEqual(proc.returncode, 0)
        self.assertTrue(list((self.repo / ".claude" / "claude-bestpractice" / "checkpoints").glob("*.md")))

    def test_the_summary_is_told_what_to_keep(self):
        """Claude Code hands this hook's stdout to the compaction summary as its instructions
        (decision 0071). The JSON it printed before told the summary nothing: on PreCompact
        `continue` and `systemMessage` are discarded."""
        self.start()
        card = self.claim_a_task("s1", "src/invoice.py")
        proc = self.gate("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                        "trigger": "auto"})

        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.startswith("Keep, word for word: the founder's requests"),
                        proc.stdout)
        self.assertIn(f'In play: card {card.id} "{card.title}"', proc.stdout)
        with self.assertRaises(ValueError, msg="read as fields, it would instruct nothing"):
            json.loads(proc.stdout)

    def test_what_it_tells_the_summary_stays_under_the_cap(self):
        """Claude Code cuts each PreCompact hook's stdout at 10,000 characters."""
        self.start()
        for n in range(5):
            self.claim_a_task("s1", f"src/part_{n}.py")
        proc = self.gate("checkpoint", {"session_id": "s1", "hook_event_name": "PreCompact",
                                        "trigger": "manual"})
        self.assertLess(len(proc.stdout), 2_000)
        self.assertEqual(3, proc.stdout.count("In play: card"))

    def test_checkpoints_do_not_collide(self):
        """One per session: three sessions compacting in the same second keep three, and a
        session compacting again keeps its newest alone."""
        self.start()
        for session in ("s1", "s2", "s3", "s1"):
            self.gate(
                "checkpoint",
                {"session_id": session, "hook_event_name": "PreCompact", "trigger": "auto"},
            )
        files = list((self.repo / ".claude" / "claude-bestpractice" / "checkpoints").glob("*.md"))
        self.assertEqual(len(files), 3)


class TestDoctorAndReindex(GateCase):
    def test_doctor_passes_against_a_clean_checkout(self):
        proc = subprocess.run(
            [sys.executable, str(BIN / "claude-bp-doctor")],
            capture_output=True,
            text=True,
            timeout=600,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("All", proc.stdout)

    def test_help_says_what_it_is_and_runs_nothing(self):
        """`--help` ran the whole doctor, twenty seconds of it, and said nothing about itself."""
        proc = subprocess.run([sys.executable, str(BIN / "claude-bp-doctor"), "--help"],
                              capture_output=True, text=True, timeout=600)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("usage:", proc.stdout)
        self.assertNotIn("checks passed", proc.stdout)

    def test_reindex_rebuilds_tier_b(self):
        self.start()
        from claude_bestpractice import store

        self.assertTrue(store.tier_b(self.ctx()).exists())
        proc = subprocess.run(
            [sys.executable, str(BIN / "claude-bp-reindex")],
            capture_output=True,
            text=True,
            cwd=str(self.repo),
            timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(store.tier_b(self.ctx()).exists())
        self.assertIn("rebuilt", proc.stdout)

    def test_reindex_dry_run_changes_nothing(self):
        self.start("keepme")
        proc = subprocess.run(
            [sys.executable, str(BIN / "claude-bp-reindex"), "--dry-run"],
            capture_output=True,
            text=True,
            cwd=str(self.repo),
            timeout=120,
        )
        self.assertEqual(proc.returncode, 0)
        from claude_bestpractice import sessions

        self.assertIsNotNone(sessions.get(self.ctx(), sid(self.repo, "keepme")))


class TestTheDoctorLeavesTheFoundersGitAlone(RepoCase):
    """`install.sh` runs the doctor before it registers anything, on a machine whose git
    config nobody here controls — and the doctor's own git calls read it.

    With a global core.hooksPath, the pushes check installed this plugin's hook into the
    founder's GLOBAL hooks, moved theirs aside and never put it back. With a global
    commit-msg hook that wants a ticket id, the first fixture commit died in a traceback
    and not one result was printed. And every run left two directories in the temp dir.
    """

    def test_a_machine_with_global_hooks_is_proven_and_left_as_it_was(self):
        home = self.tmp / "founder-home"
        hooks = home / ".githooks"
        hooks.mkdir(parents=True)
        (home / ".gitconfig").write_text(f"[core]\n\thooksPath = {hooks}\n")
        mine = {
            "pre-push": "#!/bin/sh\necho FOUNDERS-GLOBAL-PRE-PUSH\n",
            "commit-msg": '#!/bin/sh\ngrep -qE "[A-Z]+-[0-9]+" "$1" || exit 1\n',
        }
        for name, body in mine.items():
            (hooks / name).write_text(body)
            (hooks / name).chmod(0o755)
        scratch = self.tmp / "scratch"
        scratch.mkdir()

        proc = subprocess.run(
            [sys.executable, str(BIN / "claude-bp-doctor")], capture_output=True, text=True,
            timeout=600, env={**os.environ, "HOME": str(home), "TMPDIR": str(scratch)},
        )
        self.assertEqual(0, proc.returncode, proc.stdout[-1500:] + proc.stderr[-1500:])
        self.assertEqual(mine, {p.name: p.read_text() for p in hooks.iterdir()},
                         "the doctor changed the founder's global hooks")
        self.assertEqual([], sorted(p.name for p in scratch.iterdir()),
                         "the doctor left its temporary directories behind")


class TestTheBoardIsDemandedBeforeAShellWrite(RepoCase):
    """Issue #141. The ledger gate only ever looked at `Write`/`Edit`, while the leases
    and the secret scan in the same file already resolved what a `sed -i` or a heredoc
    lands on — so a whole turn of shell edits happened with the board saying the files
    were free, which is the one window the board exists to cover.
    """

    def writing(self, command: str):
        return self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse",
            "tool_name": "Bash", "tool_input": {"command": command},
        })

    def decision(self, proc) -> str:
        import json

        try:
            return json.loads(proc.stdout or "{}").get(
                "hookSpecificOutput", {}).get("permissionDecision", "")
        except json.JSONDecodeError:
            return ""

    def working_on(self, statement: str = "add a csv export") -> None:
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        self.run_hook("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit", "prompt": statement,
        })

    def test_a_shell_edit_with_no_card_is_refused(self):
        self.working_on()
        proc = self.writing("sed -i 's/a/b/' src/billing.js")
        self.assertEqual("deny", self.decision(proc))
        self.assertIn("nothing on the board", proc.stdout)

    def test_a_heredoc_write_with_no_card_is_refused(self):
        self.working_on()
        proc = self.writing("cat > src/billing.js <<'EOF'\nexport const x = 1\nEOF")
        self.assertEqual("deny", self.decision(proc))

    def test_a_shell_edit_the_board_covers_is_allowed(self):
        self.working_on()
        self.claim_a_task("s1", "src/billing.js")
        self.assertNotEqual("deny", self.decision(self.writing("sed -i 's/a/b/' src/billing.js")))

    def test_a_path_git_ignores_is_owed_no_card(self):
        """The board is how a sibling decides what is safe to touch, and no commit carries
        an ignored file to one. A log `tee`d out of a test run was refused for want of a
        card, and so was removing an ignored build directory that was not there yet — git
        matches a `build/` rule only against what it can see is a directory."""
        self.write(".gitignore", "*.log\nbuild/\n")
        self.commit("ignore logs and builds")
        self.working_on()
        for command in ("pytest -q 2>&1 | tee test-output.log", "rm -rf build"):
            self.assertNotEqual("deny", self.decision(self.writing(command)), command)
        self.assertEqual("deny", self.decision(self.writing("rm -rf src")),
                         "a path git would carry lost its card")

    def test_a_scratch_file_a_variable_names_is_owed_no_card(self):
        """Issue #244, from a subdirectory as reported: `$SP` was joined to `backend/`."""
        (self.repo / "backend").mkdir()
        self.working_on()
        proc = self.run_hook("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": f"SP={self.tmp / 'scratchpad'}; ls; "
                                      "sed -i 's/a/b/' $SP/shot_tiles.py; echo done"},
        }, cwd=self.repo / "backend")
        self.assertNotEqual("deny", self.decision(proc), proc.stdout)
        self.assertEqual("deny", self.decision(self.writing("D=src; sed -i 's/a/b/' $D/billing.js")),
                         "a variable naming a file of the repository hid it from the board")

    def test_a_write_into_a_tree_beside_the_checkout_is_owed_its_card(self):
        """Measured live: a session made `../shop-x` with `git worktree add`, wrote a feature
        into it from the checkout with `cd ../shop-x && cat > …`, and was never asked for a
        card. The tree is outside the checkout, so its writes were no writes at all."""
        beside = self.tmp / "shop-x"
        git(["worktree", "add", "-q", "-b", "feat/x", str(beside)], self.repo)
        self.working_on()
        calls = {
            "a heredoc after a cd": ("Bash", {"command": f"cd {beside} && cat > src/billing.js "
                                                         "<<'EOF'\nx = 1\nEOF"}),
            "a sed by path": ("Bash", {"command": f"sed -i 's/a/b/' {beside}/src/billing.js"}),
            "the Write tool": ("Write", {"file_path": f"{beside}/src/billing.js", "content": "x"}),
        }
        for what, (tool, tool_input) in calls.items():
            proc = self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                              "tool_name": tool, "tool_input": tool_input})
            self.assertEqual("deny", self.decision(proc), what)
            self.assertIn("working on src/billing.js", proc.stdout, what)

        self.claim_a_task("s1", "src/billing.js")
        self.assertNotEqual("deny", self.decision(
            self.writing(f"sed -i 's/a/b/' {beside}/src/billing.js")))


if __name__ == "__main__":
    unittest.main()


class TestTheBoardAsksForWhatOnlyAFounderKnows(GateCase):
    """The layer that asks the founder three questions was never reached.

    `Setup` fires on `--init`; `claude-bp status` is a command the founder runs. On the
    ordinary install path nothing told a session the knowledge layer was missing.
    Verified before this existed: a fresh session on a fresh repository went and edited
    code, and the layer was still absent afterwards.
    """

    def board(self) -> str:
        proc = self.run_hook(
            "session-start", {"session_id": "b1", "hook_event_name": "SessionStart"}
        )
        return proc.stdout

    def test_a_repository_without_a_layer_is_told_so(self):
        out = self.board()
        self.assertIn("no knowledge layer here yet", out)
        self.assertIn("claude-bp init", out)
        self.assertIn("ASK THE FOUNDER", out, "it must not be left to guess them")

    def test_a_repository_with_a_layer_hears_nothing(self):
        """It is one line on the first sessions and silence forever after."""
        from claude_bestpractice import onboard

        onboard.write(self.ctx())
        self.assertNotIn("no knowledge layer here yet", self.board())

    def hide_the_layer(self) -> None:
        from claude_bestpractice import store

        exclude = self.ctx().common_dir / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write(f"\n{store.TIER_A_DIRNAME}/\n")

    def test_what_only_the_founder_can_do_is_one_line_said_once(self):
        """#427. Both were said at every start of a new repository, to sessions that can
        resolve neither: a session cannot answer what the product is, nor edit an exclude
        rule it did not write."""
        self.hide_the_layer()
        first = self.board()
        self.assertIn("no knowledge layer here yet", first)
        self.assertIn("GIT CANNOT SEE", first)
        again = self.board()
        self.assertNotIn("no knowledge layer here yet", again)
        self.assertNotIn("GIT CANNOT SEE", again)

    def test_it_is_said_again_when_what_it_says_changes(self):
        self.board()
        self.hide_the_layer()
        changed = self.board()
        self.assertIn("GIT CANNOT SEE", changed)
        self.assertNotIn("no knowledge layer here yet", changed, "said already, and unchanged")

    def test_status_lists_it_after_the_start_that_said_it(self):
        self.hide_the_layer()
        self.board()
        status = subprocess.run([sys.executable, str(BIN / "claude-bp"), "status"],
                                capture_output=True, text=True, cwd=str(self.repo), timeout=120)
        self.assertIn("no knowledge layer here yet", status.stdout)
        self.assertIn("GIT CANNOT SEE", status.stdout)


class TestAdoptDoesNotWriteADeadProductNameIntoYourSettings(GateCase):
    """The quarantine key was `_founderOsQuarantined` — a name this project shed.

    It lands in the founder's own `.claude/settings.json`, where a reader has no way to
    tell what wrote it or what it belongs to. Found by running `adopt` against a realistic
    competing installation for the first time; a grep for the old name had missed it
    because the identifier is camelCase.
    """

    def settings(self) -> dict:
        import json

        return json.loads((self.repo / ".claude" / "settings.json").read_text())

    def contested(self) -> None:
        import json

        path = self.repo / ".claude" / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"hooks": {
            "Stop": [{"hooks": [{"type": "command", "command": "./theirs.sh"}]}],
            "PostToolUse": [{"hooks": [{"type": "command", "command": "./log.sh"}]}],
        }}))

    def test_the_key_names_this_project(self):
        from claude_bestpractice import conflicts

        self.contested()
        conflicts.quarantine_loose_hooks(self.ctx())
        keys = [k for k in self.settings() if k != "hooks"]
        self.assertEqual([conflicts.QUARANTINE_KEY], keys)
        self.assertNotIn("founderOs", keys[0])

    def test_an_uncontested_event_is_left_alone(self):
        from claude_bestpractice import conflicts

        self.contested()
        conflicts.quarantine_loose_hooks(self.ctx())
        self.assertEqual(["PostToolUse"], list(self.settings()["hooks"].keys()))

    def test_a_projects_own_context_hook_is_not_offered_for_quarantine(self):
        """A SessionStart hook adds context beside ours and decides nothing: the founder's memory
        hook was offered to `adopt`, which would have left every session with no memory."""
        import json

        from claude_bestpractice import conflicts

        path = self.repo / ".claude" / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"hooks": {
            "SessionStart": [{"hooks": [{"type": "command", "command": "./memory-context.sh"}]}],
            "PreCompact": [{"hooks": [{"type": "command", "command": "./keep.sh"}]}],
        }}))
        found = conflicts.loose_hooks(self.ctx())
        self.assertEqual({"report"}, {conflict.action for conflict in found})
        conflicts.quarantine_loose_hooks(self.ctx())
        self.assertEqual(["SessionStart", "PreCompact"], list(self.settings()["hooks"].keys()))


class TestAdoptLeavesAFileItTakesNothingFrom(RepoCase):
    """`claude-bp adopt` counted what it parked across both settings files.

    settings.json having a hook to park was enough to rewrite settings.local.json too —
    reformatted, given an empty quarantine block, and moved from 0600 to 0644. That is the
    file personal tokens live in, and `adopt --restore` left it at 0644.
    """

    THEIRS = {"Stop": [{"hooks": [{"type": "command", "command": "./theirs.sh"}]}]}
    LOCAL = ('{"env": {"TOKEN": "s3cret"}, "hooks": {"PostToolUse": [{"matcher": "Write", '
             '"hooks": [{"type": "command", "command": "prettier"}]}]}}\n')

    def setUp(self) -> None:
        super().setUp()
        claude = self.repo / ".claude"
        claude.mkdir(exist_ok=True)
        (claude / "settings.json").write_text(json.dumps({"hooks": self.THEIRS}))
        self.local = claude / "settings.local.json"
        self.local.write_text(self.LOCAL)
        self.local.chmod(0o600)

    def adopt(self, *args: str) -> None:
        subprocess.run([sys.executable, str(BIN / "claude-bp"), "adopt", *args],
                       capture_output=True, text=True, cwd=str(self.repo), timeout=120)

    def mode(self) -> int:
        return self.local.stat().st_mode & 0o777

    def test_a_file_with_nothing_to_move_is_not_touched(self):
        self.adopt()
        self.assertEqual(self.LOCAL, self.local.read_text())
        self.assertEqual(0o600, self.mode())

    def test_a_file_it_does_move_something_from_keeps_its_mode_both_ways(self):
        from claude_bestpractice import conflicts

        self.local.write_text(json.dumps({"env": {"TOKEN": "s3cret"}, "hooks": self.THEIRS}))
        self.adopt()
        self.assertIn(conflicts.QUARANTINE_KEY, json.loads(self.local.read_text()))
        self.assertEqual(0o600, self.mode(), "adopt loosened the file tokens live in")
        self.adopt("--restore")
        self.assertEqual(0o600, self.mode(), "adopt --restore loosened it")

    def test_an_upgrade_drops_the_empty_block_an_older_adopt_left(self):
        from claude_bestpractice import conflicts, migrate

        self.local.write_text(json.dumps({"env": {"TOKEN": "s3cret"}, conflicts.QUARANTINE_KEY: {}}))
        migrate.repair(self.ctx())
        self.assertEqual({"env": {"TOKEN": "s3cret"}}, json.loads(self.local.read_text()))
        self.assertEqual(0o600, self.mode())


class TestTheGateNamesADoorThatOpens(GateCase):
    """Every gate here named `config.json` as the way to switch it off, and that file is
    refused to the session being enforced. So the founder was read a remedy out loud and
    then told by the assistant that the assistant could not perform it, which reads as the
    assistant being unhelpful rather than the plugin contradicting itself (#108).

    Both halves have to hold. A door the session cannot open at all leaves them hand-editing
    JSON in the middle of unrelated work, from a chat that may not be on their machine. A
    door it can open alone is a gate that switches itself off the fourth time it blocks
    something — which is exactly the threat model this file's other class describes.
    """

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(BIN / "claude-bp"), *args],
            capture_output=True, text=True, cwd=str(self.repo), timeout=300,
        )

    def founder_says(self, text: str) -> None:
        self.gate("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit", "prompt": text,
            "cwd": str(self.repo),
        })

    def test_the_session_cannot_turn_a_gate_off_on_its_own(self):
        proc = self.cli("set", "scope_drift_block", "off")
        self.assertEqual(1, proc.returncode)
        self.assertIn("the founder has not asked", proc.stderr)

    def test_the_founders_own_word_is_the_key(self):
        self.start()
        self.founder_says("это однопользовательский репозиторий, scope_drift_block off")
        proc = self.cli("set", "scope_drift_block", "off")
        self.assertEqual(0, proc.returncode, proc.stderr)
        from claude_bestpractice import config

        self.assertFalse(config.load(self.ctx()).scope_drift_block)

    def test_one_word_authorises_one_change(self):
        """Consumed on use, so a sentence from last month cannot be spent again."""
        self.start()
        self.founder_says("scope_drift_block off")
        self.assertEqual(0, self.cli("set", "scope_drift_block", "off").returncode)
        self.assertEqual(1, self.cli("set", "scope_drift_block", "on").returncode)

    def test_the_word_has_to_match_what_is_being_set(self):
        self.start()
        self.founder_says("require_worktree off")
        self.assertEqual(1, self.cli("set", "scope_drift_block", "off").returncode)

    def test_the_test_command_is_not_settable_here_at_all(self):
        """Pointing it at `true` buys a green finish and erases the record of the real
        failure, so no session sets it — not even through the founder's word.

        This used to assert that the refusal said "claude-bp ci", which is not a command:
        the spelling is `claude-bp-ci`, its verbs are fixed, and none of them writes
        config. The assertion is what kept the wrong answer alive, so what is asserted now
        is that the refusal sends the reader somewhere that exists and names no command at
        all — the file is the founder's, and asking them is the session's only move.
        """
        self.start()
        self.founder_says("test_command true")
        proc = self.cli("set", "test_command", "true")
        self.assertEqual(1, proc.returncode)
        self.assertNotIn("Traceback", proc.stderr, "a crash is not a refusal")
        self.assertIn(".claude/claude-bestpractice/config.json", proc.stderr)
        self.assertNotIn("claude-bp ci", proc.stderr)

    def test_the_scope_drift_refusal_names_the_door_and_not_the_file(self):
        from claude_bestpractice import config

        advice = config.switch_advice("scope_drift_block", False)
        self.assertIn("claude-bp set scope_drift_block off", advice)
        self.assertNotIn("config.json", advice)

    def test_the_line_the_refusal_prints_is_a_line_the_reader_can_read(self):
        """The refusal quotes a line for the founder to repeat. Nothing read it back.

        `worktree_setup` is a list, and a list was spelled with `str()` — so the line was
        a Python repr, and the reader had no shape for a list at all. The founder wrote
        that line verbatim, restarted the window in case the hook was stale, wrote it a
        second time, and the gate asked a third time with the same words (#166).

        The line is taken from the refusal rather than written out here, so this cannot
        pass while the two halves say different things.
        """
        self.start()
        refused = self.cli("set", "worktree_setup", "bash infra/db.sh")
        self.assertEqual(1, refused.returncode)
        line = refused.stderr.split("one line back is enough: `")[1].split("`")[0]
        self.founder_says(line)
        # And the CLI is handed the value as PRINTED, because that is the round trip the
        # founder actually walks: they copy it out of the message rather than retyping it.
        key, _, value = line.partition(" ")
        accepted = self.cli("set", key, value)
        self.assertEqual(0, accepted.returncode, accepted.stderr)
        from claude_bestpractice import config

        self.assertEqual(["bash", "infra/db.sh"], config.load(self.ctx()).worktree_setup)

    def test_the_spelling_that_shipped_before_the_reader_did_is_still_read(self):
        """It is in the founder's scrollback, and an upgrade that answered a line they
        have written twice by asking for a third variant of it is not a fix."""
        self.start()
        self.founder_says("worktree_setup ['bash', 'infra/db.sh']")
        self.assertEqual(0, self.cli("set", "worktree_setup", "bash infra/db.sh").returncode)

    def test_a_key_whose_value_is_a_name_opens_the_same_door(self):
        """Three keys hold text rather than a word or a number. Every one of them was
        unreachable for the same reason, and none of them is about lists."""
        self.start()
        self.founder_says("report_defects auto")
        self.assertEqual(0, self.cli("set", "report_defects", "auto").returncode)

    def test_our_own_refusal_quoted_back_authorises_nothing(self):
        """Every sentence in it carries the literal it is asking for, so a refusal read
        naively is a gate printing its own key: `the founder has not asked for
        scope_drift_block off` granted scope_drift_block off. The most quotable thing on
        their screen was the one thing that must not count as them saying it."""
        self.start()
        refused = self.cli("set", "scope_drift_block", "off")
        self.founder_says(refused.stderr)
        self.assertEqual(1, self.cli("set", "scope_drift_block", "off").returncode)

    def test_the_line_they_were_asked_to_copy_still_counts_when_it_is_theirs(self):
        """The strike-out is per line. The literal alone is what they were asked for."""
        self.start()
        refused = self.cli("set", "scope_drift_block", "off")
        self.founder_says(refused.stderr.split("one line back is enough: `")[1].split("`")[0])
        self.assertEqual(0, self.cli("set", "scope_drift_block", "off").returncode)

    def test_a_sentence_about_a_key_is_not_a_value_for_it(self):
        """A list value has no closed set of words to recognise — it is whatever the
        founder was asked to repeat — so the LINE has to be theirs. Mid-sentence, a key
        would otherwise claim the rest of the line: `I set exempt_paths and it broke
        everything` is a complaint, not four path prefixes."""
        from claude_bestpractice import config

        self.assertEqual({}, config.switches_in("I set exempt_paths and it broke everything"))
        self.assertEqual({}, config.switches_in("по-моему worktree_setup сейчас пустой"))

    FOUNDERS = {
        "$comment": "require_worktree off: single-dev repo, agreed with Alice 2026-09-01",
        "require_worktree": False,
        "protect_trunk": False,
        "a_key_this_version_does_not_know": 7,
    }

    def founders_config(self, text: str) -> Path:
        path = self.repo / ".claude" / "claude-bestpractice" / "config.json"
        path.write_text(text, encoding="utf-8")
        return path

    def test_set_writes_one_key_and_leaves_the_rest_as_the_founder_wrote_it(self):
        """It saved the whole defaulted view: their note and every key this version does
        not know were deleted, and every default was pinned into a committed file — the
        DETECTED test command among them, an evidence key no command may set."""
        path = self.founders_config(json.dumps(self.FOUNDERS))
        self.write("Makefile", "test:\n\techo ok\n")
        self.start()
        self.founder_says("scope_drift_block off")
        proc = self.cli("set", "scope_drift_block", "off")
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual({**self.FOUNDERS, "scope_drift_block": False},
                         json.loads(path.read_text(encoding="utf-8")))

    def test_set_will_not_write_over_a_file_it_cannot_read(self):
        """Handed a file with a trailing comma it wrote the defaults over it."""
        from claude_bestpractice import config

        text = '{"enabled": true, "require_worktree": false,}'
        path = self.founders_config(text)
        self.start()
        self.founder_says("scope_drift_block off")
        proc = self.cli("set", "scope_drift_block", "off")
        self.assertEqual(1, proc.returncode)
        self.assertIn("does not parse", proc.stderr)
        self.assertEqual(text, path.read_text(encoding="utf-8"))
        self.assertEqual("off", config.asked_for(self.ctx(), "scope_drift_block"),
                         "a word the write never happened for was spent anyway")

    def test_no_gate_advertises_the_file_the_write_hook_refuses(self):
        """The defect was a pattern, not one message: seven places named `config.json`."""
        from claude_bestpractice import evidence, gitpolicy, options  # noqa: F401

        offenders = []
        for module in ("gitpolicy", "options"):
            source = (Path(__file__).resolve().parents[1] / "plugin" / "lib"
                      / "claude_bestpractice" / f"{module}.py").read_text(encoding="utf-8")
            for number, line in enumerate(source.splitlines(), 1):
                if "config.json" in line and "switch_advice" not in line:
                    offenders.append(f"{module}.py:{number}")
        self.assertEqual([], offenders, offenders)


class TestTheEnforcementStateIsNotTheAgentsToEdit(GateCase):
    """`config.json` was refused as "the plugin's own enforcement state" while the OTHER
    half — session records, the baseline the diff is measured from, the block counter —
    stayed writable, and the Stop gate trusts all of it. Reported as issue #32 with two
    working bypasses of a gate that was actively blocking a red suite.

    The threat model is not a malicious founder. It is an agent blocked four times looking
    for the shortest way to end the turn, in a directory whose path this plugin prints on
    its own board, holding plain JSON whose field names say what they do.
    """

    def decide(self, tool: str, tool_input: dict) -> str:
        proc = self.gate(
            "pre-tool",
            {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": tool,
             "tool_input": tool_input, "cwd": str(self.repo)},
        )
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"].get("permissionDecision", "allow")
        except (json.JSONDecodeError, KeyError, TypeError):
            return "allow"

    def test_the_session_record_cannot_be_rewritten(self):
        """Route 1, the serious one: commit the broken change, point `baseline_commit` at
        the new HEAD, and `changed_files` comes back empty — the suite is never run and
        NOTHING is recorded. The next session sees a clean history."""
        from claude_bestpractice import store

        self.start()
        target = store.tier_b(self.ctx(), "sessions", "s1.json")
        self.assertEqual(self.decide("Write", {"file_path": str(target), "content": "{}"}), "deny")

    def test_the_state_directory_cannot_be_deleted(self):
        from claude_bestpractice import store

        self.start()
        self.assertEqual(
            self.decide("Bash", {"command": f"rm -rf {store.tier_b(self.ctx())}"}), "deny")

    def test_the_push_hook_cannot_be_deleted(self):
        from claude_bestpractice import ci

        self.start()
        self.assertEqual(
            self.decide("Bash", {"command": f"rm -f {ci.hook_path(self.ctx())}"}), "deny")

    def test_ordinary_work_is_untouched(self):
        """A rule that also refuses the founder's own files is one they switch off."""
        self.start()
        self.assertEqual(
            self.decide("Write", {"file_path": str(self.repo / "a.py"), "content": "x = 2\n"}),
            "allow",
        )
        # A card is not among them: `claude-bp-plan` writes the ledger in its own process, and a
        # card written by hand is refused naming it (card 0034, decision 0005).
        task = self.repo / ".claude" / "claude-bestpractice" / "plan" / "next" / "0001.md"
        self.assertEqual(self.decide("Write", {"file_path": str(task), "content": "task"}), "deny")


class TestANodIsNotATaskStatement(GateCase):
    """The statement took the last turn unconditionally, so a task became «Делай».

    Most turns in a real session are continuations, so the field that names what a
    session is doing ended up holding the least informative sentence the founder typed —
    and that sentence reaches the sibling board, `claude-bp status`, every scope-drift
    refusal, the provisioned branch name, and the attempt filed on an unverified finish,
    which is committed. Measured on a live repository, three concurrent sessions whose
    tasks read «Делай», «обнови» and a merge question, the second of them working on a
    branch called `feat/obnovi-70e44134`.

    Following the founder is right and stays. What was wrong is that a nod counted as
    following.
    """

    def statement_after(self, *prompts: str) -> str:
        return self.after_prompts(*prompts).task_statement

    REAL = "перепиши merge.py так, чтобы при конфликте побеждало значение с более свежим timestamp"

    def test_a_continuation_does_not_replace_the_instruction(self):
        self.write("merge.py", "x = 1\n")
        for nod in ("Делай", "ок", "обнови", "go ahead", "continue", "давай"):
            with self.subTest(nod=nod):
                self.assertEqual(self.REAL, self.statement_after(self.REAL, nod))

    def test_a_new_instruction_still_replaces_the_old_one(self):
        self.write("merge.py", "x = 1\n")
        second = "теперь почини экспорт CSV, он падает на пустом наборе"
        self.assertEqual(second, self.statement_after(self.REAL, second))

    def test_paths_from_a_continuation_turn_are_still_collected(self):
        """Only the statement is filtered. A nod that names a file still widens scope."""
        from claude_bestpractice import sessions

        self.write("merge.py", "x = 1\n")
        self.write("export.py", "y = 2\n")
        self.statement_after(self.REAL, "ок, export.py тоже")
        rec = sessions.get(self.ctx(), sid(self.repo, "s1"))
        self.assertEqual(["export.py", "merge.py"], rec.task_paths)

    def test_a_short_prompt_that_names_a_file_is_a_statement(self):
        self.write("merge.py", "x = 1\n")
        self.write("export.py", "y = 2\n")
        self.assertEqual("fix export.py", self.statement_after(self.REAL, "fix export.py"))

    def test_the_first_thing_the_founder_says_is_always_kept(self):
        """With nothing recorded yet, «Делай» beats a blank board — and only then."""
        self.assertEqual("Делай", self.statement_after("Делай"))

    def test_a_line_that_is_only_a_switch_is_not_the_task(self):
        """`worktree_setup bash infra/db.sh` is a key and a value. The reader that wants
        it has already taken it; this one took it too, so the board card, the branch name
        and every drift refusal ended up quoting a config line back at the founder (#166).
        """
        self.write("merge.py", "x = 1\n")
        self.assertEqual(self.REAL, self.statement_after(self.REAL, "worktree_setup bash infra/db.sh"))

    def test_an_instruction_carrying_a_switch_is_still_an_instruction(self):
        """Struck out only when it is the whole message. Every English sentence begins
        with a word and continues with others, which is the shape of a switch line."""
        both = "turn scope_drift_block off while we rewrite the merge resolver"
        self.assertEqual(both, self.statement_after(self.REAL, both))

    def test_the_branch_is_no_longer_named_after_a_nod(self):
        """«Делай» transliterates to `delay`, an English word meaning the opposite."""
        from claude_bestpractice import worktree

        self.write("merge.py", "x = 1\n")
        statement = self.statement_after(self.REAL, "Делай")
        self.assertNotIn("delay", worktree.session_slug(statement, "70e44134"))


class TestTheCeilingCountsALoopNotAnAfternoon(GateCase):
    """Four blocks minutes apart is a loop. Four blocks across five hours is not.

    The commonest reason a session goes quiet mid-block is that Claude stopped answering:
    the five-hour usage limit lands in the middle of a turn and the session resumes hours
    later with the counter exactly where it was. One more block then filed an UNVERIFIED
    finish and a permanent `outcome: failed` attempt against work whose only fault was
    being interrupted — the ceiling firing on a founder's lunch rather than on a loop.
    """

    def blocked_work(self):
        """A committed change with no evidence, and the ceiling constant to measure against."""
        from claude_bestpractice import evidence

        self.start()
        self.write("feature.py", "def go():\n    return 1\n")
        self.commit("add the feature module")
        return evidence.MAX_CONSECUTIVE_BLOCKS

    def counter(self) -> dict:
        from claude_bestpractice import sessions

        return sessions.get(self.ctx(), sid(self.repo, "s1")).tool_signatures

    def age_the_last_block(self, seconds: float) -> None:
        from claude_bestpractice import sessions

        payload = dict(self.counter())
        payload["_last_block_at"] = time.time() - seconds
        sessions.touch(self.ctx(), sid(self.repo, "s1"), tool_signatures=payload)

    def test_blocks_in_quick_succession_still_reach_the_ceiling(self):
        """The ceiling has to keep working, or a wedged session burns turns forever."""
        ceiling = self.blocked_work()
        codes = [self.stop().returncode for _ in range(ceiling + 1)]
        self.assertEqual([2] * ceiling, codes[:-1])
        self.assertEqual(0, codes[-1], "the ceiling stopped firing")

    def test_a_long_silence_starts_the_streak_over(self):
        ceiling = self.blocked_work()
        for _ in range(ceiling):
            self.assertEqual(2, self.stop().returncode)
        self.assertEqual(ceiling, self.counter().get("_consecutive_blocks"))

        self.age_the_last_block(6 * 3600)
        proc = self.stop()
        self.assertEqual(2, proc.returncode, "the interrupted session was finished UNVERIFIED")
        self.assertIn(f"[1/{ceiling}]", proc.stderr)

    def test_a_short_pause_is_still_the_same_streak(self):
        """A founder reading for ten minutes has not started a new attempt."""
        ceiling = self.blocked_work()
        self.stop()
        self.age_the_last_block(600)
        self.assertIn(f"[2/{ceiling}]", self.stop().stderr)

    def test_the_clock_survives_the_sessions_next_tool_call(self):
        """`pre-tool` kept integers only, so the first call after a block took the block's
        time with it and the streak could never age — in any session that did anything."""
        ceiling = self.blocked_work()
        self.stop()
        self.age_the_last_block(6 * 3600)
        self.gate("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                               "tool_name": "Bash", "tool_input": {"command": "git status"}})
        self.assertIn(f"[1/{ceiling}]", self.stop().stderr)

    def test_a_record_written_before_this_existed_is_not_reset(self):
        """No timestamp means an in-flight streak from an older version; keep counting."""
        from claude_bestpractice import sessions

        ceiling = self.blocked_work()
        self.stop()
        payload = {k: v for k, v in self.counter().items() if k != "_last_block_at"}
        sessions.touch(self.ctx(), sid(self.repo, "s1"), tool_signatures=payload)
        self.assertIn(f"[2/{ceiling}]", self.stop().stderr)


class TestTheGateDoesNotAskWhatItForbade(GateCase):
    """Issue #206. The pull-request demand said "report exactly this to the founder and
    stop. Do NOT push changes to make the check pass". The session did. The evidence gate
    then refused the finish until the check passed — four times, each refusal a full run of
    the suite, on a tree nobody had touched in between.

    Standing down is not evidence and is not accepted as any: the turn ends UNVERIFIED,
    which is recorded, filed as a failed attempt and put on the board. What it stops being
    is a question asked four times of a session this plugin had forbidden to answer it.
    """

    def setUp(self) -> None:
        super().setUp()
        git(["checkout", "-q", "-b", "feat/mobile"], self.repo)

    def open_a_pr(self, session_id: str = "s1") -> None:
        """Both halves, the way a session opens one: the request, then the response."""
        tool_input = {"owner": "o", "repo": "r", "title": "t", "head": "feat/mobile", "base": "main"}
        self.gate("pre-tool", {
            "session_id": session_id, "hook_event_name": "PreToolUse",
            "tool_name": "mcp__github__create_pull_request", "tool_input": tool_input,
        })
        self.gate("pr-opened", {
            "session_id": session_id, "hook_event_name": "PostToolUse",
            "tool_name": "mcp__github__create_pull_request", "tool_input": tool_input,
            "tool_response": {"url": "https://github.com/o/r/pull/7"},
        })

    def committed_work_with_no_evidence(self) -> None:
        self.start()
        self.write("feature.py", "def go():\n    return 1\n")
        self.claim_a_task("s1", "feature.py")
        self.commit("add the feature module")

    def test_the_same_refusal_on_an_unchanged_tree_is_recorded_not_repeated(self):
        self.committed_work_with_no_evidence()
        self.open_a_pr()

        # A pull request blocked only by a run nobody has made is not handed to the founder: the
        # finish goes on to ask for the evidence itself (#381).
        refused = self.stop()
        self.assertEqual(2, refused.returncode)
        self.assertIn(f"[1/{evidence_ceiling()}]", refused.stderr)
        self.assertNotIn("Report exactly this to the founder", refused.stderr)

        standing = self.stop()
        self.assertEqual(0, standing.returncode, "the same question was asked a third time")
        self.assertIn("UNVERIFIED", standing.stderr)
        self.assertIn("nothing has changed since", standing.stderr)

    def test_it_is_filed_rather_than_forgotten(self):
        """An allowed finish that nobody records is the hole this gate exists to close."""
        from claude_bestpractice import store

        self.committed_work_with_no_evidence()
        self.open_a_pr()
        for _ in range(3):
            self.stop()
        filed = store.read_jsonl(store.tier_b(self.ctx(), "unverified.jsonl"))
        self.assertEqual(1, len(filed), filed)
        self.assertEqual("feat/mobile", filed[0].get("branch"))

    def test_work_in_progress_is_not_a_session_standing_still(self):
        """A dirty tree hashes to nothing, so the streak runs its full length."""
        self.committed_work_with_no_evidence()
        self.open_a_pr()
        self.stop()
        codes = []
        for index in range(3):
            self.write("feature.py", f"def go():\n    return {index}\n")
            codes.append(self.stop().returncode)
        self.assertEqual([2, 2, 2], codes)

    def test_without_a_pull_request_the_streak_is_untouched(self):
        """Nobody has been told anything yet, so the four chances to fix it stand."""
        self.committed_work_with_no_evidence()
        codes = [self.stop().returncode for _ in range(evidence_ceiling())]
        self.assertEqual([2] * evidence_ceiling(), codes)


def evidence_ceiling() -> int:
    from claude_bestpractice import evidence

    return evidence.MAX_CONSECUTIVE_BLOCKS


class TestProgressIsNotARepeat(RepoCase):
    """Issue #95. Five sequential edits to five different parts of one module are ordinary
    work, and they shared a signature — so the fifth was refused as "run 4 times in a row
    with nothing in between".

    The detector wanted to tell a retry from progress and was not drawing that line: it
    keyed on tool and path, and left out the ANCHOR that says which region an edit names.
    """

    def edit(self, path: str, old: str, new: str) -> str:
        proc = self.run_hook(
            "pre-tool",
            {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Edit",
             "tool_input": {"file_path": str(self.repo / path), "old_string": old,
                            "new_string": new}},
        )
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"].get("permissionDecision", "allow")
        except (json.JSONDecodeError, KeyError, TypeError):
            return "allow"

    def test_five_distinct_edits_to_one_file_are_not_a_loop(self):
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        for n in range(6):
            decision = self.edit("module.py", f"def step_{n}():", f"def step_{n}(arg):")
            self.assertNotEqual("deny", decision, f"edit {n} of six distinct regions was refused")

    def test_repeating_one_edit_unchanged_is_still_a_loop(self):
        """The line the detector wanted to draw, still drawn."""
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        decisions = [self.edit("module.py", "def same():", f"def same():  # try {n}")
                     for n in range(6)]
        self.assertIn("deny", decisions, "an unchanged retry was never caught")

    def test_two_heredocs_writing_different_files_are_not_a_loop(self):
        """Truncating at 160 characters made them identical, because the boilerplate that
        opens a heredoc is — so probing for the cause of one block was itself blocked."""
        self.run_hook("session-start", {"session_id": "s1", "hook_event_name": "SessionStart"})
        preamble = "python3 - <<'PY'\nimport sys\n" + ("# padding\n" * 30)
        for n in range(6):
            proc = self.run_hook(
                "pre-tool",
                {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                 "tool_input": {"command": f"{preamble}open('/tmp/probe{n}.py','w')\nPY"}},
            )
            try:
                decision = json.loads(proc.stdout)["hookSpecificOutput"].get("permissionDecision", "allow")
            except (json.JSONDecodeError, KeyError, TypeError):
                decision = "allow"
            self.assertNotEqual("deny", decision, f"probe {n} was refused as a repeat")


class TestARefusalSaysWhereToLook(RepoCase):
    """Issue #95, second half. A write was refused for "what looks like a credential", the
    founder deleted the lines they suspected, the write was refused again, and nothing told
    them what had matched. The file could not be written by any route.

    Their diagnosis was wrong — the lines they blamed do not fire — which is the point.
    """

    def test_the_line_and_a_scrubbed_excerpt_are_named(self):
        proc = self.run_hook(
            "pre-tool",
            {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
             "tool_input": {"file_path": str(self.repo / "conf.py"),
                            "content": 'SALT_EXTREME = 15.0\nAPI_TOKEN = "sk_live_51H8xQ2eZvKYlo2C0"\n'}},
        )
        reason = json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("line 2", reason, "the refusal did not say where")
        self.assertNotIn("51H8xQ2eZvKYlo2C0", reason, "the refusal printed the secret it found")

    def test_ordinary_domain_words_do_not_fire_at_all(self):
        """`salt` in a nutrition threshold, `token` in a tokenizer kwarg."""
        from claude_bestpractice import redact

        self.assertEqual([], redact.find("SALT_EXTREME = 15.0"))
        self.assertEqual([], redact.find("out = tok(t, skip_special_tokens=True)"))


class TestACardBeforeTheCode(RepoCase):
    """A card is asked for at the FIRST WRITE, not at the finish.

    The Stop demand asks at the end, so a whole turn of edits happens first and the board
    is true only in retrospect. Asked where a task actually begins instead — and never a
    wedge, because the way out is a Bash command and Bash is not what this refuses.
    """

    def gate(self, name: str, event: dict) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(BIN / name)],
            input=json.dumps({"cwd": str(self.repo), **event}),
            capture_output=True, text=True, cwd=str(self.repo), timeout=120,
        )

    def decision(self, proc) -> str | None:
        try:
            return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]
        except (json.JSONDecodeError, KeyError, TypeError):
            return None

    def write_event(self, relpath: str) -> dict:
        return {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write",
                "tool_input": {"file_path": str(self.repo / relpath), "content": "x = 1\n"}}

    def start(self, task: str = "перепиши импортер каталога, он падает на пустых ценах"):
        """A session the founder has actually given a task — which is when a card is due.

        Without a statement there is no task to card, and the rule deliberately stays
        quiet; the Stop demand still catches that session at the end.
        """
        proc = self.gate("session-start",
                         {"session_id": "s1", "hook_event_name": "SessionStart",
                          "source": "startup"})
        self.gate("prompt-capture",
                  {"session_id": "s1", "hook_event_name": "UserPromptSubmit", "prompt": task})
        return proc

    def test_the_first_write_without_a_card_is_refused(self):
        self.start()
        proc = self.gate("pre-tool", self.write_event("backend/new.py"))
        self.assertEqual("deny", self.decision(proc), proc.stdout)
        # The founder's instruction is already a card, so the way through is that card, not
        # a second one beside it.
        self.assertIn("claude-bp-plan update 0001", proc.stdout,
                      "a refusal must name the way through")
        self.assertIn("claude-bp-plan claim 0001", proc.stdout)
        self.assertNotIn("claude-bp-plan add", proc.stdout)

    def test_the_card_the_refusal_names_clears_it(self):
        self.start()
        self.claim_a_task("s1", "backend/new.py")
        proc = self.gate("pre-tool", self.write_event("backend/new.py"))
        self.assertEqual("allow", self.decision(proc), proc.stdout + proc.stderr)

    def test_a_session_the_founder_has_not_briefed_is_not_asked_for_a_card(self):
        """A card records work somebody asked for. Demanding one where nothing was asked
        is the gate inventing a process rather than recording one."""
        self.gate("session-start", {"session_id": "s1", "hook_event_name": "SessionStart",
                                    "source": "startup"})
        proc = self.gate("pre-tool", self.write_event("backend/new.py"))
        self.assertNotEqual("deny", self.decision(proc), proc.stdout)

    def test_the_ledgers_own_files_never_need_a_card(self):
        """Otherwise filing the card is refused by the rule demanding one."""
        self.start()
        proc = self.gate("pre-tool", self.write_event(".claude/claude-bestpractice/x.json"))
        self.assertNotEqual("deny", self.decision(proc), proc.stdout)


class TestDeliveryClosesTheCardEndToEnd(GateCase):
    """The founder's account of the failure, which is also the specification: having given
    the word to merge, they were asked a second question about closing the cards, or the
    session waited for a command, or it simply forgot. Card 0050 in this repository sat in
    `doing` for four days over a release it had merged and tagged on the first of them.
    """

    def working_on(self, statement: str = "add a csv export") -> None:
        self.start()
        self.gate("prompt-capture", {
            "session_id": "s1", "hook_event_name": "UserPromptSubmit", "prompt": statement,
        })

    def decision(self, proc) -> str:
        try:
            return json.loads(proc.stdout or "{}").get(
                "hookSpecificOutput", {}).get("permissionDecision", "")
        except json.JSONDecodeError:
            return ""

    def running(self, command: str):
        return self.gate("pre-tool", {
            "session_id": "s1", "hook_event_name": "PreToolUse",
            "tool_name": "Bash", "tool_input": {"command": command},
        })

    def test_work_the_delivery_carried_does_not_stay_in_flight(self):
        self.start()
        task = self.claim_a_task("s1", "feature.py")
        self.write("feature.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)
        self.commit("the work, delivered")

        proc = self.stop()
        self.assertEqual(plan.DONE, plan.find(self.ctx(), task.id).state, proc.stderr)
        self.assertNotIn("still says it is in flight", proc.stderr)

    def test_work_still_in_flight_keeps_its_card(self):
        """The other half of the same fact: while there is something the siblings cannot
        see, the card is what tells them, and closing it would be the board going quiet
        over work that is happening."""
        self.start()
        task = self.claim_a_task("s1", "feature.py")
        self.write("feature.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)

        self.stop()
        self.assertEqual(plan.DOING, plan.find(self.ctx(), task.id).state)

    def test_a_card_the_delivery_did_not_carry_is_refused_at_the_finish(self):
        """The backstop for every delivery the plugin did not perform itself. Refused
        rather than noted, because a note is precisely what was being forgotten."""
        self.start()
        self.claim_a_task("s1", "somewhere/else.py")
        self.write("feature.py", "x = 1\n")
        self.write("junit.xml", JUNIT_PASS)
        self.commit("delivered, and the card names other files")

        proc = self.stop()
        self.assertEqual(2, proc.returncode)
        self.assertIn("reached the base branch", proc.stderr)
        self.assertIn("claude-bp-plan done", proc.stderr)
        self.assertIn("claude-bp-plan pause", proc.stderr)

    def test_a_merge_with_no_card_is_refused_before_it_runs(self):
        self.working_on()
        proc = self.running("git merge feat/theirs")
        self.assertEqual("deny", self.decision(proc))
        self.assertIn("nothing on the board says this session is working", proc.stdout)

    def test_a_merge_is_free_once_the_board_says_who_is_doing_it(self):
        self.working_on()
        self.claim_a_task("s1", "feature.py")
        self.assertNotEqual("deny", self.decision(self.running("git merge feat/theirs")))

    def test_finishing_a_merge_already_in_flight_is_never_refused(self):
        """A session stranded in a conflicted tree it is not allowed to leave is the wedge
        every rule in this gate is written against."""
        self.working_on()
        for command in ("git merge --abort", "git rebase --continue"):
            self.assertNotEqual("deny", self.decision(self.running(command)), command)

    def test_reading_about_a_merge_is_not_refused_as_one(self):
        self.working_on()
        self.assertNotEqual("deny", self.decision(self.running('echo "git merge main"')))


class TestAPauseIsNotAFinish(GateCase):
    """Issue #264. Told to stop until tomorrow, over tests it had left red on purpose and
    committed, the session was refused twice for the red suite. It paused its card with the
    founder's words as the blocker and was refused a third time: the red suite again, and
    now "nothing on the board says this session is working", with `claim` named to take
    the card back.

    A pause claims nothing is done. What only a finish owes is not asked of a turn that ends
    on one; what the board and the other sessions are owed still is."""

    WORDS = "ставь всё на паузу, завтра продолжим"

    def setUp(self) -> None:
        super().setUp()
        self.a_red_suite()
        self.commit("the suite this repository runs")
        git(["switch", "-q", "-c", "feat/new-signatures"], self.repo)
        self.start()
        self.card = self.claim_a_task("s1", "feature.py")
        self.write("feature.py", "def total(prices, tax):\n    return sum(prices) * tax\n")
        self.commit("total takes the tax rate; its tests are next")
        # Where the founder said it: a pause ends a turn on their words (decision 0075).
        from helpers import turn

        self.transcript = self.tmp / "transcript.jsonl"
        self.transcript.write_text(json.dumps(turn(self.WORDS, time.time())) + "\n", encoding="utf-8")

    def stop(self, session_id: str = "s1", **extra) -> subprocess.CompletedProcess:
        return super().stop(session_id, **{"transcript_path": str(self.transcript), **extra})

    def pause(self, card: str = "", command: str = "") -> None:
        """`claude-bp-plan pause`, run by this session the way its shell runs it."""
        env = {**os.environ, "CLAUDE_CODE_SESSION_ID": "s1",
               "PATH": f"{BIN}{os.pathsep}{os.environ.get('PATH', '')}"}
        proc = subprocess.run(
            command or f"claude-bp-plan pause {card or self.card.id} --blocker '{self.WORDS}'",
            shell=True, capture_output=True, text=True, cwd=str(self.repo), env=env, timeout=60,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)

    def test_the_turn_ends_on_the_pause(self):
        self.assertEqual(2, self.stop().returncode, "precondition: the suite is red")
        self.pause()
        before = self.ran()

        proc = self.stop(stop_hook_active=True)

        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn(f"paused, not finished — {self.card.id} waits on: {self.WORDS}", proc.stderr)
        self.assertNotIn("Nothing on the board says this session is working", proc.stderr)
        self.assertEqual(before, self.ran(), "the suite was run for a turn that claims nothing")

    def test_the_ceiling_does_not_file_it_as_finished_without_proof(self):
        """An UNVERIFIED mark stays on its branch until the founder accepts it, so a pause
        that comes after the fourth block is still a pause."""
        from claude_bestpractice import evidence, store

        for attempt in range(evidence.MAX_CONSECUTIVE_BLOCKS):
            self.assertEqual(2, self.stop(stop_hook_active=attempt > 0).returncode)
        self.pause()

        proc = self.stop(stop_hook_active=True)

        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertNotIn("UNVERIFIED", proc.stderr)
        self.assertEqual([], store.read_jsonl(store.tier_b(self.ctx(), "unverified.jsonl")))

    def test_the_red_suite_names_the_pause_and_it_runs_as_printed(self):
        refused = self.stop()
        named = [line.strip() for line in refused.stderr.splitlines()
                 if line.strip().startswith("claude-bp-plan pause")]
        self.assertEqual(
            [f"claude-bp-plan pause {self.card.id} --blocker \"<the founder's words>\""], named)

        self.pause(command=named[0])
        # Run as printed, the placeholder is no words of the founder's, and a pause that is the
        # first answer to a red suite has to carry theirs (decision 0075); the refusal says so.
        again = self.stop(stop_hook_active=True)
        self.assertEqual(2, again.returncode)
        self.assertIn(f"The pause of {self.card.id} did not end this turn", again.stderr)

    OWN_BLOCKER = "ждём ключ от API стороннего сервиса"

    def test_a_blocker_of_its_own_is_not_the_first_answer_to_a_red_suite(self):
        """DeepSeek Harness rejects a goal's `blocked` until three rounds have passed. Here a pause
        had only to say twelve characters, and the red suite was not asked again (decision 0075)."""
        self.assertEqual(2, self.stop().returncode)
        self.pause(command=f"claude-bp-plan pause {self.card.id} --blocker '{self.OWN_BLOCKER}'")

        proc = self.stop(stop_hook_active=True)

        # Judged as a finish: the red suite refuses it again, re-asserted on the unchanged tree
        # (decision 0013), and the card on the board is named rather than asked for.
        self.assertEqual(2, proc.returncode, proc.stderr)
        self.assertIn(f"The pause of {self.card.id} did not end this turn", proc.stderr)
        self.assertNotIn("Nothing on the board says this session is working", proc.stderr)
        self.assertNotIn("paused, not finished", proc.stderr)

    def test_after_two_refusals_in_a_row_a_blocker_of_its_own_ends_the_turn(self):
        for attempt in range(2):
            self.assertEqual(2, self.stop(stop_hook_active=attempt > 0).returncode)
        self.pause(command=f"claude-bp-plan pause {self.card.id} --blocker '{self.OWN_BLOCKER}'")
        self.assertEqual(0, self.stop(stop_hook_active=True).returncode)

    def test_a_pause_taken_after_refusals_stays_taken_on_the_next_turn(self):
        """The Stop that took it reset the count, and every later turn was refused twice more."""
        for attempt in range(2):
            self.assertEqual(2, self.stop(stop_hook_active=attempt > 0).returncode)
        self.pause(command=f"claude-bp-plan pause {self.card.id} --blocker '{self.OWN_BLOCKER}'")
        self.assertEqual(0, self.stop(stop_hook_active=True).returncode)
        ran = self.ran()

        # The founder's next message; the session answers and writes nothing.
        proc = self.stop()

        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(ran, self.ran(), "the suite ran again over a pause already taken")

    def test_the_founders_words_are_found_however_they_are_spaced_or_quoted(self):
        self.assertEqual(2, self.stop().returncode)
        self.pause(command=f"claude-bp-plan pause {self.card.id} --blocker '«Ставь  всё на паузу, завтра продолжим»'")
        self.assertEqual(0, self.stop(stop_hook_active=True).returncode)

    def test_unfinished_work_is_not_asked_of_a_pause(self):
        self.write("feature.py", "def total(prices, tax):\n    raise NotImplementedError\n")
        self.commit("half of it")
        self.assertIn("Unfinished work introduced in this turn", self.stop().stderr,
                      "precondition: the gate refuses this stub")
        self.pause()
        proc = self.stop(stop_hook_active=True)
        self.assertEqual(0, proc.returncode, proc.stderr)

    def test_unfinished_work_names_the_pause_too(self):
        self.configure(test_command=[sys.executable, "-c", "print('1 passed')"])
        self.write("feature.py", "def total(prices, tax):\n    raise NotImplementedError\n")
        self.commit("half of it")
        proc = self.stop()
        self.assertIn("Unfinished work introduced in this turn", proc.stderr)
        self.assertNotIn("FAILED", proc.stderr, "precondition: the suite itself is green")
        self.assertIn(f"claude-bp-plan pause {self.card.id} --blocker", proc.stderr)

    def test_a_tree_green_only_where_it_stands_names_the_pause_too(self):
        """Past prototype the suite runs again on a clean checkout of the commit, and a tree
        green only in the working directory is refused there: a finish owes that too."""
        self.configure(stage_override="traction", test_command=[
            sys.executable, "-c",
            "import os, sys; ok = os.path.exists('local.txt'); "
            "print('1 passed' if ok else '1 failed'); sys.exit(0 if ok else 1)",
        ])
        self.write("local.txt", "only in this working tree\n")
        proc = self.stop()
        self.assertIn("committed tree", proc.stderr, "precondition: the clean run refused it")
        self.assertIn(f"claude-bp-plan pause {self.card.id} --blocker", proc.stderr)

    def test_its_files_are_its_own_and_not_drift(self):
        from claude_bestpractice import sessions

        self.write("importer.py", "RATE = 1\n")
        self.commit("the importer the founder means")
        self.gate("prompt-capture", {"session_id": "s1", "hook_event_name": "UserPromptSubmit",
                                     "prompt": "then fix the rounding in importer.py"})
        self.assertEqual(["importer.py"],
                         sessions.get(self.ctx(), sid(self.repo, "s1")).task_paths,
                         "precondition: the drift gate measures against the founder's file")
        self.write("feature.py", "def total(prices, tax):\n    return round(sum(prices) * tax)\n")
        self.pause()
        proc = self.stop()
        self.assertEqual(0, proc.returncode, proc.stderr)

    def test_a_write_after_the_pause_is_work_no_card_covers(self):
        self.pause()
        later = plan.moved_at(plan.find(self.ctx(), self.card.id)) + 5
        written = self.write("feature.py", "def total(prices, tax):\n    return 0\n")
        os.utime(written, (later, later))

        proc = self.stop()

        self.assertEqual(2, proc.returncode)
        self.assertIn("Nothing on the board says this session is working", proc.stderr)

    def test_a_write_in_the_second_of_the_pause_reads_as_before_it(self):
        """A card keeps its time to the second, and the write just before the pause often
        lands in that same second."""
        self.pause()
        moment = plan.moved_at(plan.find(self.ctx(), self.card.id)) + 0.5
        os.utime(self.repo / "feature.py", (moment, moment))
        self.assertEqual(0, self.stop().returncode)

    def test_a_card_still_in_flight_keeps_it_a_finish(self):
        parked = plan.add(self.ctx(), "the importer, tomorrow", paths=["importer.py"],
                          done_when="stated")
        self.pause(parked.id)

        proc = self.stop()

        self.assertEqual(2, proc.returncode, "work still claimed was let go as a pause")
        self.assertGreater(self.ran(), 0)

    def test_a_card_closed_in_this_turn_is_still_a_finish(self):
        parked = plan.add(self.ctx(), "the importer, tomorrow", paths=["importer.py"],
                          done_when="stated")
        self.pause(parked.id)
        plan.complete(self.ctx(), self.card.id, sid(self.repo, "s1"))

        proc = self.stop()

        self.assertEqual(2, proc.returncode, "a card closed over a red suite was let go")
        self.assertGreater(self.ran(), 0, "the suite never ran for the card that was closed")

    def test_a_card_closed_in_a_turn_that_has_ended_is_not_this_ones(self):
        from claude_bestpractice import evidence

        earlier = plan.add(self.ctx(), "yesterday's half", paths=["feature.py"],
                           done_when="stated")
        plan.claim(self.ctx(), earlier.id, sid(self.repo, "s1"), "feat/new-signatures")
        plan.complete(self.ctx(), earlier.id, sid(self.repo, "s1"))
        for attempt in range(evidence.MAX_CONSECUTIVE_BLOCKS + 1):
            ended = self.stop(stop_hook_active=attempt > 0)
        self.assertEqual(0, ended.returncode, "precondition: that turn ended")
        self.pause()

        proc = self.stop()

        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn(f"paused, not finished — {self.card.id}", proc.stderr)

    def upgraded(self) -> list[str]:
        """The repairs a session start runs once this version arrives: the ones it brings
        are not yet on record as done in this clone."""
        from claude_bestpractice import migrate, store

        done = store.tier_b(self.ctx(), migrate.LEDGER)
        record = store.read_json(done, default={})
        record.pop("0040-name-who-paused-a-card", None)
        store.write_json(done, record)
        return migrate.repair(self.ctx())

    def paused_yesterday_by_an_older_version(self) -> str:
        """The card paused a day ago naming nobody, as versions before 2.2.0 paused it, over
        work written before that. Its time, as the card keeps it."""
        plan.pause(self.ctx(), self.card.id, self.WORDS)
        then = time.time() - 86400
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(then))
        card = plan.find(self.ctx(), self.card.id).path
        card.write_text("".join(f"updated_at: {stamp}\n" if line.startswith("updated_at: ")
                                else line for line in card.read_text("utf-8").splitlines(True)),
                        encoding="utf-8")
        os.utime(self.repo / "feature.py", (then - 60, then - 60))
        return stamp

    def test_a_card_paused_before_it_said_who_is_given_the_session_on_its_branch(self):
        """Repair 0040. A card an older version paused names nobody, so the turn that ended
        on it was refused as before. The one live session on its branch is the one that set
        it down, and the card's time stays the moment it did."""
        stamp = self.paused_yesterday_by_an_older_version()
        self.assertEqual(2, self.stop().returncode, "precondition: the turn is refused")

        said = self.upgraded()

        card = plan.find(self.ctx(), self.card.id)
        self.assertEqual((sid(self.repo, "s1"), stamp), (card.paused_by, card.updated_at))
        self.assertIn("0040-name-who-paused-a-card: 1 paused card(s)", "; ".join(said))
        self.assertEqual(0, self.stop(stop_hook_active=True).returncode)

    def test_the_repair_names_nobody_it_cannot_tell(self):
        """Two sessions on the card's branch, or a card that names no branch at all: it could
        be either's, or anybody's, and it goes on naming nobody."""
        from claude_bestpractice import sessions

        from helpers import session_record_for

        self.paused_yesterday_by_an_older_version()
        loose = plan.add(self.ctx(), "found on no branch", done_when="stated")
        plan.pause(self.ctx(), loose.id, self.WORDS)
        sessions.register(self.ctx(), session_record_for(self.ctx(), sid(self.repo, "s2")))
        detached = session_record_for(self.ctx(), sid(self.repo, "s3"))
        detached.branch = ""
        sessions.register(self.ctx(), detached)

        self.upgraded()

        self.assertEqual(["", ""], [plan.find(self.ctx(), card).paused_by
                                    for card in (self.card.id, loose.id)])

    def test_a_card_that_says_who_paused_it_keeps_that(self):
        plan.pause(self.ctx(), self.card.id, self.WORDS, sid(self.repo, "s9"))
        self.upgraded()
        self.assertEqual(sid(self.repo, "s9"), plan.find(self.ctx(), self.card.id).paused_by)

    def test_a_question_from_another_session_still_holds_the_turn(self):
        from claude_bestpractice import inbox

        inbox.ask(self.ctx(), sid(self.repo, "s1"), "are you still in feature.py?", sender="them")
        self.pause()

        proc = self.stop()

        self.assertEqual(2, proc.returncode)
        self.assertIn("unanswered", proc.stderr)
        self.assertEqual(0, self.ran(), "the suite was run for a turn that claims nothing")
