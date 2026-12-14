"""Card 0281: a Codex chat stands on the board while it runs and leaves it when it closes.

Codex names no process to its hooks and puts no session on their environment. Its owner is the
first codex / codex.exe above the hook, which proves the app runs, not the chat: one app serves
many threads. So a Codex record is live while no SessionEnd came since its last hook and that
process still runs with its start time; it is dead once that process is gone, as a Claude record
is once its CLI is. Only where the owner cannot be read does the rollout, written within the dead
ceiling, keep it.
A CLI a Codex shell call starts learns its session from `VBW_SESSION_ID`, which pre-tool
sets on a line that runs one of the plugin's own CLIs.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import time
import unittest
from unittest import mock

from helpers import BIN, LIB, sid
from test_codex_gates_answer_as_codex_reads import FIXTURES, CodexCase, codex_refusal

from vibecode_bestway import claude_process, codex_process, hookio, hostos, plan, sessions, store

THREAD = json.loads((FIXTURES / "SessionStart.json").read_text(encoding="utf-8"))["session_id"]
LONG_AGO = sessions.HEARTBEAT_DEAD_SECONDS + 3600


class CodexChat(CodexCase):
    def setUp(self):
        super().setUp()
        self.rollout = self.tmp / "rollout.jsonl"
        self.rollout.write_text("{}\n", encoding="utf-8")
        self.me = sid(self.repo, THREAD)

    def started(self, source: str = "startup") -> None:
        proc = self.codex("session-start", "SessionStart.json", source=source)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)

    def ended(self) -> None:
        proc = self.codex("session-end", "SessionEnd.json")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertEqual("", codex_refusal("SessionEnd", proc), proc.stdout + proc.stderr)

    def live(self) -> set[str]:
        return {record.session_id for record in sessions.live_sessions(self.ctx())}


class TestACodexChatOnTheBoard(CodexChat):
    def test_a_chat_registered_at_its_start_is_live_on_the_board(self):
        self.started()
        self.assertIn(self.me, self.live())
        self.assertEqual(hookio.CODEX, sessions.get(self.ctx(), self.me).host)

    def test_session_end_takes_it_off_the_board_at_once(self):
        self.started()
        self.ended()
        self.assertNotIn(self.me, self.live())
        self.assertIn(self.me, {record.session_id for record in sessions.reap(self.ctx())})

    def test_a_resumed_chat_is_back_on_the_board(self):
        self.started()
        self.ended()
        self.started("resume")
        self.assertIn(self.me, self.live())

    def test_a_claude_session_is_not_ended_by_a_codex_close(self):
        self.start("s1")
        self.ended()
        self.assertIn(sid(self.repo, "s1"), self.live())


class TestADeadCodexChatIsReaped(CodexChat):
    def aged(self, *, codex_runs: bool, rollout_age: float, hook_age: float = LONG_AGO,
             trust: str = sessions.PID_TRUST_CODEX) -> set[str]:
        """The chat's record, its last hook `hook_age` seconds ago, its owner running or gone, and
        its rollout last written `rollout_age` seconds ago; what a reap takes then."""
        self.started()
        if codex_runs:
            owner, started = os.getpid(), claude_process.start_time(os.getpid())
        else:
            gone = subprocess.Popen([sys.executable, "-c", ""])
            gone.wait()
            owner, started = gone.pid, "1"
        path = store.tier_b(self.ctx(), sessions.SESSIONS_DIR, f"{sessions.safe_id(self.me)}.json")
        raw = json.loads(path.read_text(encoding="utf-8"))
        then = time.time() - hook_age
        raw.update(pid=owner, pid_fingerprint=started, pid_trust=trust,
                   started_at=then, heartbeat_at=then)
        path.write_text(json.dumps(raw), encoding="utf-8")
        written = time.time() - rollout_age
        os.utime(self.rollout, (written, written))
        return {record.session_id for record in sessions.reap(self.ctx())}

    def test_a_chat_whose_rollout_is_past_the_ceiling_and_whose_codex_is_gone_is_reaped(self):
        self.assertIn(self.me, self.aged(codex_runs=False, rollout_age=LONG_AGO))

    def test_a_chat_whose_codex_exited_without_session_end_is_reaped_at_once(self):
        # As seen live: `codex exec` ended normally, fired no SessionEnd, and its record stood
        # on later boards and held leases 18 minutes on.
        self.assertIn(self.me, self.aged(codex_runs=False, rollout_age=18 * 60, hook_age=18 * 60))

    def test_a_rollout_written_lately_keeps_a_chat_whose_owner_cannot_be_read(self):
        self.assertNotIn(self.me, self.aged(codex_runs=False, rollout_age=60,
                                            trust=sessions.PID_TRUST_PARENT))

    def test_a_codex_still_running_keeps_it(self):
        self.assertNotIn(self.me, self.aged(codex_runs=True, rollout_age=LONG_AGO))


@unittest.skipIf(hostos.windows(), "the rewritten line is a POSIX shell's here")
class TestACliACodexShellCallStartsKnowsItsSession(CodexChat):
    def test_a_card_the_cli_files_is_the_chats(self):
        self.started()
        line = f"{shlex.quote(str(BIN / 'vbw-plan'))} add 'filed from codex'"
        proc = self.codex("pre-tool", "PreToolUse.Bash.json", tool_input={"command": line})
        self.assertEqual("", codex_refusal("PreToolUse", proc), proc.stdout + proc.stderr)
        said = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual("allow", said["permissionDecision"])
        env = {key: value for key, value in os.environ.items()
               if key not in ("CLAUDE_CODE_SESSION_ID", hookio.SESSION_ENV)}
        ran = subprocess.run(["bash", "-c", said["updatedInput"]["command"]], cwd=str(self.repo),
                             env=env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(0, ran.returncode, ran.stdout + ran.stderr)
        filed = [card for card in plan.load_all(self.ctx()) if card.title == "filed from codex"]
        self.assertEqual([self.me], [card.opened_by for card in filed])

    def test_a_line_that_runs_no_cli_of_the_plugin_is_not_rewritten(self):
        proc = self.codex("pre-tool", "PreToolUse.Bash.json")
        self.assertEqual("", codex_refusal("PreToolUse", proc), proc.stdout + proc.stderr)
        self.assertNotIn("updatedInput", proc.stdout)


class TestTheSessionIsSaidInTheShellCodexRuns(unittest.TestCase):
    def test_powershell_sets_it_with_its_own_syntax(self):
        with mock.patch.object(hostos, "windows", return_value=True):
            line = hookio.told_its_session("vbw-plan list", "it's")
        self.assertEqual("$env:VBW_SESSION_ID='it''s'; vbw-plan list", line)

    def test_a_cli_reads_it_before_claude_codes(self):
        with mock.patch.dict(os.environ, {hookio.SESSION_ENV: "codex-thread",
                                          "CLAUDE_CODE_SESSION_ID": "claude-chat"}):
            self.assertEqual("codex-thread", hookio.current_session_id(""))


@unittest.skipUnless(hostos.has_proc(), "the walk reads /proc here; Windows has its snapshot")
class TestTheCodexAboveAHook(unittest.TestCase):
    def test_the_first_codex_above_is_the_owner_with_its_start(self):
        tmp = self.scratch()
        codex = tmp / "codex"
        os.symlink(sys.executable, codex)
        probe = (f"import json, os, sys; sys.path.insert(0, {str(LIB)!r}); "
                 "from vibecode_bestway import claude_process, codex_process; "
                 "print(json.dumps([list(codex_process.owner()), os.getppid(), "
                 "claude_process.start_time(os.getppid())]))")
        relay = "import subprocess, sys; sys.exit(subprocess.run(sys.argv[1:]).returncode)"
        proc = subprocess.run([str(codex), "-c", relay, sys.executable, "-c", probe],
                              capture_output=True, text=True, timeout=60, check=True)
        (owner, started), parent, parent_started = json.loads(proc.stdout)
        self.assertEqual((parent, parent_started), (owner, started))

    def test_a_process_with_no_codex_above_has_no_owner(self):
        # Codex may have launched the suite. Supply only the parent links and let
        # the walk read the helper's real name and start time from /proc.
        helper = self.scratch() / "codex-helper"
        os.symlink(sys.executable, helper)
        with subprocess.Popen([str(helper), "-c", "import sys; sys.stdin.read()"],
                              stdin=subprocess.PIPE) as parent:
            parents = {os.getpid(): parent.pid, parent.pid: 1}
            with mock.patch.object(codex_process, "parent_of", side_effect=parents.__getitem__):
                self.assertEqual((0, ""), codex_process.owner())

    def scratch(self):
        import tempfile
        from pathlib import Path

        made = Path(tempfile.mkdtemp(prefix="bp-codex-owner-"))
        self.addCleanup(hostos.remove_tree, made)
        return made


if __name__ == "__main__":
    unittest.main()
